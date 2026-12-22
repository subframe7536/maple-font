from __future__ import annotations

import time
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.utils.files import archive_fonts, join_path
from scripts.utils.logging import TaskName, log_task, log_task_complete, logger

if TYPE_CHECKING:
    from collections.abc import Sequence

    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.cache import StageCacheTracker
    from scripts.pipeline.plan import BuildPlan


def log_build_start(
    font_config: ResolvedConfig,
    target_styles: Sequence[str] | None,
) -> float:
    """Log the resolved build summary and return the wall-clock start timestamp."""
    start_time = time.time()
    cjk_entries = font_config.get_selected_cjk_entries()
    cjk_summary = "off"
    if cjk_entries:
        locales = ", ".join(entry.display_name for entry in cjk_entries)
        cjk_summary = f"{font_config.cjk_output_format} ({locales})"
    options = [
        label
        for enabled, label in (
            (font_config.use_hinted, "hinting"),
            (font_config.enable_ligature, "ligatures"),
        )
        if enabled
    ]
    details = [
        f"  Formats: {', '.join(item.upper() for item in font_config.formats)}",
        f"  Styles: {', '.join(target_styles) if target_styles else 'all'}",
        f"  Options: {', '.join(options) or 'none'}",
        f"  Nerd Font: {'on' if font_config.nerd_font.enable else 'off'}",
        f"  CJK: {cjk_summary}",
        f"  Cache: {'on' if font_config.cache else 'off'}",
    ]
    if font_config.archive:
        details.append("  Archive: on")
    if font_config.width != "default":
        details.append(
            "  Width: "
            f"{font_config.width} "
            f"({font_config.glyph_width} -> "
            f"{font_config.get_target_width()}, "
            f"suffix {font_config.get_width_name()})",
        )
    if font_config.line_height != 1:
        details.append(f"  Line height: {font_config.line_height:g}")
    version = font_config.version_str.removeprefix("Version ")
    log_task(
        TaskName.BUILD,
        "%s %s\n%s",
        font_config.family_name,
        version,
        "\n".join(details),
    )
    return start_time


def archive_build_outputs(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    cache_tracker: StageCacheTracker,
    requested_stages: list[str],
) -> None:
    """Archive completed stage outputs into zip bundles."""
    started_at = log_task(TaskName.ARCHIVE, "Archive build outputs")
    archive_dir = join_path(runtime_context.output_dir, "archive")
    makedirs(archive_dir, exist_ok=True)

    cjk_locale_names = {
        entry.locale_name for entry in font_config.get_selected_cjk_entries()
    }
    cjk_archive_dirs = {locale_name.upper() for locale_name in cjk_locale_names}
    nf_directory_name = font_config.get_nf_variant().directory_name
    nf_cjk_archive_dirs = {
        f"{nf_directory_name}-{locale_name}".upper() for locale_name in cjk_locale_names
    }
    unhinted_dirs = {
        nf_directory_name.upper(),
        *cjk_archive_dirs,
        *nf_cjk_archive_dirs,
    }

    groups: dict[Path, list[Path]] = {}
    for stage in requested_stages:
        for path in cache_tracker.completed_paths(stage):
            groups.setdefault(path.parent, []).append(path)

    archive_count = 0
    for output_path, files in sorted(groups.items()):
        suffix = (
            "-unhinted"
            if output_path.name.upper() in unhinted_dirs and not font_config.use_hinted
            else ""
        )
        _, zip_file_name_without_ext = archive_fonts(
            family_name_compact=font_config.family_name_compact,
            suffix=suffix,
            source_file_or_dir_path=output_path,
            files=files,
            build_config_path=join_path(
                runtime_context.output_dir,
                "build-config.json",
            ),
            target_parent_dir_path=archive_dir,
        )
        archive_count += 1
        logger.info(
            "Saved archive to %s",
            join_path(archive_dir, f"{zip_file_name_without_ext}.zip"),
        )
    log_task_complete(started_at, f"{archive_count} archives")


def log_build_finish(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan,
    start_time: float,
) -> None:
    """Log the final build summary."""
    freeze_str = (
        font_config.freeze_config_str
        if font_config.freeze_config_str != ""
        else "default config"
    )
    time_diff = time.time() - start_time
    output_root = Path(runtime_context.output_dir).resolve()
    cjk_locales = (
        ", ".join(entry.locale_name for entry in font_config.get_selected_cjk_entries())
        or "none"
    )
    log_task(
        TaskName.BUILD,
        "Build completed, took %.2fs:\n"
        "  Directory: %s\n"
        "  Family: %s\n"
        "  Width: %s units\n"
        "  Feature configuration: %s\n"
        "  Nerd Font: %s\n"
        "  CJK: %s (%s)",
        time_diff,
        output_root,
        font_config.family_name,
        font_config.get_target_width(),
        freeze_str,
        "built"
        if plan.build_nerd_font or plan.build_nerd_font_variable
        else "not built",
        cjk_locales,
        "built" if plan.cjk_targets else "not built",
    )
