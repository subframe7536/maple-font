#!/usr/bin/env python3
"""Build Maple Mono: work out what is missing, build it, and record the result."""

from __future__ import annotations

import shutil
from itertools import groupby
from operator import attrgetter
from typing import TYPE_CHECKING

from scripts.pipeline.archive import archive_outputs
from scripts.pipeline.cache import Cache
from scripts.pipeline.command import run_command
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


def run_build(cfg: ResolvedConfig) -> None:
    """Build every output the config asks for."""
    started = announce_build(cfg)
    if not cfg.cache:
        clear_build_outputs()

    cache = Cache(cfg)
    outputs = Outputs(cfg, cache)
    wanted = outputs.wanted()
    stale = outputs.stale()
    layout = outputs.layout(stale)

    invalidate_overwritten_outputs(cache, stale, wanted)
    try:
        build_outputs(cfg, stale, layout)
    finally:
        clear_temporary_build_files()
    if cfg.cleanup:
        clear_compile_cache()

    prune_unowned_output_files(wanted, layout)
    write_build_record(cfg, cache, outputs, wanted)

    if cfg.archive:
        archive_outputs(cfg, wanted, layout)
    if cfg.qa:
        run_googlefonts_qa(cfg)
    announce_finish(cfg, started)


def main(args: list[str] | None = None, version: str | None = None) -> None:
    """CLI entry point used by ``build.py`` and release tasks."""
    run_command(run_build, args, version)


def clear_build_outputs() -> None:
    """Remove all existing build outputs when cache reuse is disabled."""
    shutil.rmtree(OUT, ignore_errors=True)


def invalidate_overwritten_outputs(
    cache: Cache, stale: list[Output], wanted: list[Output]
) -> None:
    """Drop cache keys for requested outputs that are about to be overwritten."""
    wanted_names = {output.name for output in wanted}
    cache.invalidate(output.name for output in stale if output.name in wanted_names)


def build_outputs(cfg: ResolvedConfig, stale: list[Output], layout: Layout) -> None:
    """Compile and build stale outputs in dependency order, then verify their files."""
    with create_build_executor(cfg, has_work=bool(stale)) as executor:
        compile_fonts(cfg, stale, executor)
        for group, outputs in groupby(stale, key=attrgetter("group")):
            group.build_all(list(outputs), layout, executor)
    for output in stale:
        require_files(output.files(layout[output.name]), output.name)


def create_build_executor(cfg: ResolvedConfig, *, has_work: bool) -> Executor:
    """Create a process pool only when parallel work is available and configured."""
    if has_work and cfg.pool_size > 1:
        return create_process_executor(
            max_workers=cfg.pool_size, fallback_to_threads=True
        )
    return SynchronousExecutor()


def clear_temporary_build_files() -> None:
    """Remove temporary compilation and internal dependency outputs."""
    shutil.rmtree(TEMP, ignore_errors=True)


def clear_compile_cache() -> None:
    """Remove cached raw gftools products after a cleanup-requested build."""
    shutil.rmtree(OUT / ".cache", ignore_errors=True)


def prune_unowned_output_files(wanted: list[Output], layout: Layout) -> None:
    """Drop files from earlier builds that the requested outputs no longer own."""
    for output in wanted:
        directory = layout[output.name]
        prune(directory, output.files(directory), output.prune_pattern)


def write_build_record(
    cfg: ResolvedConfig, cache: Cache, outputs: Outputs, wanted: list[Output]
) -> None:
    """Persist the resolved config and output keys for the next build."""
    for output in wanted:
        cache.record(output.name, outputs.key(output))
    write_json(OUT / "build-config.json", cfg.to_build_record(), indent=4, atomic=True)
    cache.save()
