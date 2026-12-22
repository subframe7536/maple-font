"""Zip the finished outputs of this build."""

from __future__ import annotations

from os import makedirs
from typing import TYPE_CHECKING

from scripts.pipeline.outputs import OUT
from scripts.utils.files import archive_fonts, join_path
from scripts.utils.logging import TaskName, log_task, log_task_complete, logger

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout, Output


def archive_outputs(cfg: ResolvedConfig, wanted: list[Output], layout: Layout) -> None:
    """Zip each output directory that this build produced or validated."""
    started_at = log_task(TaskName.ARCHIVE, "Archive build outputs")
    archive_dir = join_path(OUT, "archive")
    makedirs(archive_dir, exist_ok=True)

    locales = {entry.locale_name for entry in cfg.get_selected_cjk_entries()}
    nf_directory_name = cfg.get_nf_variant().directory_name
    unhinted_dirs = {
        nf_directory_name.upper(),
        *(locale.upper() for locale in locales),
        *(f"{nf_directory_name}-{locale}".upper() for locale in locales),
    }

    groups: dict[Path, list[Path]] = {}
    for output in wanted:
        for path in output.files(layout[output.name]):
            groups.setdefault(path.parent, []).append(path)

    for directory, files in sorted(groups.items()):
        suffix = (
            "-unhinted"
            if directory.name.upper() in unhinted_dirs and not cfg.use_hinted
            else ""
        )
        _, zip_name = archive_fonts(
            family_name_compact=cfg.family_name_compact,
            suffix=suffix,
            source_file_or_dir_path=directory,
            files=files,
            build_config_path=join_path(OUT, "build-config.json"),
            target_parent_dir_path=archive_dir,
        )
        logger.info("Saved archive to %s", join_path(archive_dir, f"{zip_name}.zip"))
    log_task_complete(started_at, f"{len(groups)} archives")
