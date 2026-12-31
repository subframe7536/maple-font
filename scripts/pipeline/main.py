#!/usr/bin/env python3
"""Build Maple Mono: work out what is missing, build it, and record the result."""

from __future__ import annotations

import shutil
from itertools import groupby
from operator import attrgetter
from typing import TYPE_CHECKING

from scripts.pipeline.cache import BuildCache
from scripts.pipeline.command import announce_build, announce_finish, run_command
from scripts.pipeline.compiler import compile_fonts
from scripts.pipeline.finish import archive_outputs, run_googlefonts_qa
from scripts.pipeline.format.cjk.output import CJKOutput
from scripts.pipeline.format.nerd_font.static import NerdFont
from scripts.pipeline.format.nerd_font.variable import NerdFontVariable
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.paths import OUT, TEMP, prune_files, require_files
from scripts.pipeline.selection import OutputPlanner
from scripts.utils.files import atomic_output, write_json
from scripts.utils.hashing import hash_file
from scripts.utils.native import NATIVE_MANIFEST_TTL_SECONDS, load_native_module
from scripts.utils.process import SynchronousExecutor, create_process_executor

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.output import Layout, Output

GOOGLEFONTS_STAGING = TEMP / "googlefonts"


def run_build(cfg: ResolvedConfig) -> dict[str, list[Path]]:
    """Return the files built or validated for each requested output directory."""
    started = announce_build(cfg)
    if not cfg.cache and not cfg.googlefonts:
        clear_build_outputs()

    cache = BuildCache(cfg)
    outputs = OutputPlanner(cfg, cache)
    wanted = outputs.wanted()
    stale = outputs.stale()
    layout = outputs.layout(stale)

    invalidate_overwritten_outputs(cache, stale, wanted)
    # Prune first: a case-insensitive filesystem keeps an overwritten file's old name.
    if not cfg.googlefonts:
        prune_unowned_output_files(wanted, layout)
    build_layout = (
        {output.name: GOOGLEFONTS_STAGING / output.dirname() for output in stale}
        if cfg.googlefonts
        else layout
    )
    try:
        if cfg.googlefonts:
            shutil.rmtree(GOOGLEFONTS_STAGING, ignore_errors=True)
        compile_and_postprocess(cfg, stale, build_layout)
        if cfg.googlefonts:
            _install_googlefonts_outputs(stale, build_layout, layout)
    finally:
        clear_temporary_build_files()
    save_build_state(cfg, cache, outputs, wanted)

    if cfg.archive:
        archive_outputs(cfg, wanted, layout)
    if cfg.qa:
        run_googlefonts_qa(cfg)
    announce_finish(cfg, started)
    return {output.dirname(): output.files(layout[output.name]) for output in wanted}


def main(
    args: list[str] | None = None, version: str | None = None
) -> dict[str, list[Path]] | None:
    """CLI entry point used by ``build.py`` and release tasks."""
    return run_command(run_build, args, version)


def clear_build_outputs() -> None:
    """Remove all existing build outputs when cache reuse is disabled."""
    shutil.rmtree(OUT, ignore_errors=True)


def invalidate_overwritten_outputs(
    cache: BuildCache, stale: list[Output], wanted: list[Output]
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


def _install_googlefonts_outputs(
    stale: list[Output], staging_layout: Layout, layout: Layout
) -> None:
    """Atomically invalidate affected cache records, then publish staged files."""
    to_publish: list[tuple[Path, Path]] = []
    seen: set[Path] = set()
    for output in stale:
        staged_dir = staging_layout[output.name]
        target_dir = layout[output.name]
        for staged in output.files(staged_dir):
            target = target_dir / staged.relative_to(staged_dir)
            if target in seen:
                continue
            seen.add(target)
            if _file_digest(staged) != _file_digest(target):
                to_publish.append((staged, target))
    if not to_publish:
        return
    BuildCache.invalidate_paths(target for _, target in to_publish)
    for staged, target in to_publish:
        with atomic_output(target) as temporary:
            shutil.copy2(staged, temporary)


def _output_uses_native(output: Output) -> bool:
    if isinstance(output, (CJKOutput, NerdFontVariable)):
        return True
    if isinstance(output, NerdFont):
        cfg = getattr(output, "cfg", None)
        return cfg is None or not cfg.uses_font_patcher()
    return False


def uses_native_accelerator(outputs: list[Output]) -> bool:
    """Return True when any scheduled output benefits from ``maple_font_native``."""
    return any(_output_uses_native(output) for output in outputs)


def compile_and_postprocess(
    cfg: ResolvedConfig, stale: list[Output], layout: Layout
) -> None:
    """Compile and build stale outputs in dependency order, then verify their files."""
    native_warmed = False
    with create_build_executor(cfg, has_work=bool(stale)) as executor:
        compile_fonts(cfg, stale, executor)
        for group, outputs in groupby(stale, key=attrgetter("group")):
            group_outputs = list(outputs)
            if not native_warmed and uses_native_accelerator(group_outputs):
                load_native_module(
                    github_mirror=cfg.github_mirror,
                    allow_download=True,
                    max_age_seconds=NATIVE_MANIFEST_TTL_SECONDS,
                )
                native_warmed = True
            group.postprocess_all(group_outputs, layout, executor)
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
        prune_files(directory, output.files(directory), output.prune_pattern)


def save_build_state(
    cfg: ResolvedConfig, cache: BuildCache, outputs: OutputPlanner, wanted: list[Output]
) -> None:
    """Persist the resolved config and output keys for the next build."""
    write_json(OUT / "build-config.json", cfg.to_build_record(), indent=4, atomic=True)
    if cfg.googlefonts:
        return
    for output in wanted:
        if isinstance(output, Ttf) and output.name == "ttf":
            ttf_dir = OUT / output.dirname()
            style_files = {
                output.style_cache_name(style): [output.style_file(ttf_dir, style)]
                for style in output.configured_styles()
            }
            cache.replace_group(output.name, output.cache_records(), style_files)
        elif isinstance(output, CJKOutput):
            if output.base_state(cache).ready:
                cache.record(
                    output.name,
                    outputs.refresh_key(output),
                    outputs.public_files(output),
                )
            else:
                cache.invalidate([output.name])
        else:
            cache.record(output.name, outputs.key(output), outputs.public_files(output))
    cache.save()
