#!/usr/bin/env python3
"""Build Maple Mono: work out what is missing, build it, and record the result."""

from __future__ import annotations

import shutil
from itertools import groupby
from operator import attrgetter
from typing import TYPE_CHECKING

from scripts.pipeline.cache import Cache
from scripts.pipeline.command import announce_build, announce_finish, run_command
from scripts.pipeline.compile import compile_fonts
from scripts.pipeline.finish import archive_outputs, run_googlefonts_qa
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.outputs import OUT, TEMP, prune, require_files
from scripts.pipeline.selection import Outputs
from scripts.utils.files import atomic_output, write_json
from scripts.utils.hashing import hash_file
from scripts.utils.process import SynchronousExecutor, create_process_executor

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout, Output

GOOGLEFONTS_STAGING = TEMP / "googlefonts"


def run_build(cfg: ResolvedConfig) -> None:
    """Build every output the config asks for."""
    started = announce_build(cfg)
    if not cfg.cache and not cfg.googlefonts:
        clear_build_outputs()

    cache = Cache(cfg)
    outputs = Outputs(cfg, cache)
    wanted = outputs.wanted()
    stale = outputs.stale()
    layout = outputs.layout(stale)

    invalidate_overwritten_outputs(cache, stale, wanted)
    build_layout = (
        {output.name: GOOGLEFONTS_STAGING / output.dirname() for output in stale}
        if cfg.googlefonts
        else layout
    )
    try:
        if cfg.googlefonts:
            shutil.rmtree(GOOGLEFONTS_STAGING, ignore_errors=True)
        build_outputs(cfg, stale, build_layout)
        if cfg.googlefonts:
            _publish_googlefonts_outputs(stale, build_layout, layout)
    finally:
        clear_temporary_build_files()
    if not cfg.googlefonts:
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
    names: list[str] = []
    for output in stale:
        if output.name not in wanted_names:
            continue
        if isinstance(output, Ttf) and output.name == "ttf":
            names.extend(
                output.style_cache_name(style) for style in output.styles_to_build
            )
        else:
            names.append(output.name)
    cache.invalidate(names)


def _file_digest(path: Path) -> str | None:
    try:
        return hash_file(path)
    except (OSError, ValueError):
        return None


def _output_cache_targets(
    output: Output, layout: Layout
) -> list[tuple[str, list[Path]]]:
    directory = layout[output.name]
    if isinstance(output, Ttf) and output.name == "ttf":
        return [
            (output.style_cache_name(style), [output.style_file(directory, style)])
            for style in output.styles_to_build
        ]
    return [(output.name, output.files(directory))]


def _snapshot_googlefonts_targets(
    stale: list[Output], layout: Layout
) -> dict[str, dict[Path, str | None]]:
    existing_keys = Cache.load_keys()
    if not existing_keys:
        return {}
    snapshot: dict[str, dict[Path, str | None]] = {}
    for output in stale:
        for cache_name, paths in _output_cache_targets(output, layout):
            if cache_name in existing_keys:
                snapshot[cache_name] = {path: _file_digest(path) for path in paths}
    return snapshot


def _invalidate_changed_googlefonts_targets(
    snapshot: dict[str, dict[Path, str | None]],
) -> None:
    invalidated = [
        cache_name
        for cache_name, before in snapshot.items()
        if any(_file_digest(path) != digest for path, digest in before.items())
    ]
    if not invalidated:
        return
    keys = Cache.load_keys()
    removed = False
    for name in invalidated:
        if name in keys:
            del keys[name]
            removed = True
    if removed:
        write_json(CACHE_FILE, {"keys": keys}, indent=2, atomic=True)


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


def prune_unowned_output_files(wanted: list[Output], layout: Layout) -> None:
    """Drop files from earlier builds that the requested outputs no longer own."""
    for output in wanted:
        directory = layout[output.name]
        prune(directory, output.files(directory), output.prune_pattern)


def write_build_record(
    cfg: ResolvedConfig, cache: Cache, outputs: Outputs, wanted: list[Output]
) -> None:
    """Persist the resolved config and output keys for the next build."""
    write_json(OUT / "build-config.json", cfg.to_build_record(), indent=4, atomic=True)
    if cfg.googlefonts:
        return
    for output in wanted:
        if isinstance(output, Ttf) and output.name == "ttf":
            cache.replace_group(output.name, output.cache_records())
        else:
            cache.record(output.name, outputs.key(output))
    cache.save()
