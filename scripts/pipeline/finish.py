"""Optional archive and QA steps for completed builds."""

from __future__ import annotations

import shutil
import subprocess
import time
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.format.variable import Variable
from scripts.pipeline.paths import OUT
from scripts.utils.errors import BuildDependencyError
from scripts.utils.files import archive_fonts, join_path
from scripts.utils.logging import (
    archive_log,
    build_log,
    log_task_complete,
    logger,
)

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.output import Layout, Output

FONTSPECTOR_EXCLUDED_CHECKS: tuple[str, ...] = ("family/win_ascent_and_descent",)


def run_googlefonts_qa(
    cfg: ResolvedConfig, *, report_path: str | Path | None = None
) -> Path:
    """Run Fontspector Google Fonts checks on built variable fonts and write report."""
    started_at = time.monotonic()
    build_log.info("Run Fontspector Google Fonts QA")
    variable = Variable(cfg)
    variable_paths = variable.files(OUT / variable.dirname())
    missing = [path for path in variable_paths if not path.is_file()]
    if missing:
        formatted = ", ".join(str(path) for path in missing)
        raise FileNotFoundError(f"Missing variable font outputs for --qa: {formatted}")

    fontspector = shutil.which("fontspector")
    if fontspector is None:
        raise BuildDependencyError(
            "Fontspector is required for --qa; install the `fontspector` binary from "
            "https://github.com/fonttools/fontspector/releases."
        )

    target_report = Path(report_path) if report_path is not None else OUT / "report.md"
    target_report.parent.mkdir(parents=True, exist_ok=True)
    command = [
        fontspector,
        "--profile",
        "googlefonts",
        *(
            arg
            for check_id in FONTSPECTOR_EXCLUDED_CHECKS
            for arg in ("--exclude-checkid", check_id)
        ),
        "--ghmarkdown",
        str(target_report),
        *(str(path) for path in variable_paths),
    ]
    result = subprocess.run(command, check=False)

    logger.info("Saved Fontspector report to %s", target_report)
    if result.returncode:
        raise SystemExit(result.returncode)
    log_task_complete(started_at, target_report.name)
    return target_report


def archive_outputs(cfg: ResolvedConfig, wanted: list[Output], layout: Layout) -> None:
    """Zip each output directory that this build produced or validated."""
    started_at = time.monotonic()
    archive_log.info("Archive build outputs")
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
            compute_hash=False,
        )
        logger.info("Saved archive to %s", join_path(archive_dir, f"{zip_name}.zip"))
    log_task_complete(started_at, f"{len(groups)} archives")
