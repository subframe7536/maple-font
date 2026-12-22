#!/usr/bin/env python3
"""Build Maple Mono: work out what is missing, build it, and record the result."""

from __future__ import annotations

import shutil
from itertools import groupby
from operator import attrgetter
from typing import TYPE_CHECKING

from scripts.pipeline.archive import archive_outputs
from scripts.pipeline.cache import Cache
from scripts.pipeline.command import Command
from scripts.pipeline.compile import compile_fonts
from scripts.pipeline.outputs import OUT, TEMP, prune, require_files
from scripts.pipeline.qa import run_googlefonts_qa
from scripts.pipeline.report import announce_build, announce_finish
from scripts.pipeline.selection import Outputs
from scripts.utils.files import write_json
from scripts.utils.process import SynchronousExecutor, create_process_executor

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout, Output


@Command
def main(cfg: ResolvedConfig) -> None:
    """Build every output the config asks for."""
    started = announce_build(cfg)
    if not cfg.cache:
        delete_previous_outputs()

    cache = Cache(cfg)
    outputs = Outputs(cfg, cache)
    wanted = outputs.wanted()
    stale = outputs.stale()
    layout = outputs.layout(stale)

    invalidate_stale_cache(cache, stale, wanted)
    try:
        build_stale_outputs(cfg, stale, layout)
    finally:
        delete_temporary_files()
    if cfg.cleanup:
        delete_compile_cache()

    remove_outdated_files(wanted, layout)
    remember_build(cfg, cache, outputs, wanted)

    if cfg.archive:
        archive_outputs(cfg, wanted, layout)
    if cfg.qa:
        run_googlefonts_qa(cfg)
    announce_finish(cfg, started)


def delete_previous_outputs() -> None:
    shutil.rmtree(OUT, ignore_errors=True)


def invalidate_stale_cache(
    cache: Cache, stale: list[Output], wanted: list[Output]
) -> None:
    """Drop cached keys for public outputs before overwriting their files."""
    wanted_names = {output.name for output in wanted}
    cache.invalidate(output.name for output in stale if output.name in wanted_names)


def build_stale_outputs(
    cfg: ResolvedConfig, stale: list[Output], layout: Layout
) -> None:
    """Compile what gftools makes, build outputs in order, then check that nothing is missing."""
    with make_executor(cfg, has_work=bool(stale)) as executor:
        compile_fonts(cfg, stale, executor)
        for group, outputs in groupby(stale, key=attrgetter("group")):
            group.build_all(list(outputs), layout, executor)
    for output in stale:
        require_files(output.files(layout[output.name]), output.name)


def make_executor(cfg: ResolvedConfig, *, has_work: bool) -> Executor:
    if has_work and cfg.pool_size > 1:
        return create_process_executor(
            max_workers=cfg.pool_size, fallback_to_threads=True
        )
    return SynchronousExecutor()


def delete_temporary_files() -> None:
    shutil.rmtree(TEMP, ignore_errors=True)


def delete_compile_cache() -> None:
    shutil.rmtree(OUT / ".cache", ignore_errors=True)


def remove_outdated_files(wanted: list[Output], layout: Layout) -> None:
    """Drop files from earlier builds that the requested outputs no longer own."""
    for output in wanted:
        directory = layout[output.name]
        prune(directory, output.files(directory), output.prune_pattern)


def remember_build(
    cfg: ResolvedConfig, cache: Cache, outputs: Outputs, wanted: list[Output]
) -> None:
    """Write the config used and the keys that decide reuse next time."""
    for output in wanted:
        cache.record(output.name, outputs.key(output))
    write_json(OUT / "build-config.json", cfg.to_build_record(), indent=4, atomic=True)
    cache.save()
