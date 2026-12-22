from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.artifacts import expected_font_stage_paths
from scripts.utils.errors import BuildDependencyError
from scripts.utils.logging import TaskName, log_task, log_task_complete, logger

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext

FONTBAKERY_EXCLUDED_CHECKS: tuple[str, ...] = ("family/win_ascent_and_descent",)
INTERPOLATABLE_LOGGER_NAME = "fontTools.varLib.interpolatable"


def run_googlefonts_qa(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    *,
    report_path: str | Path | None = None,
) -> Path:
    """Run FontBakery Google Fonts checks on built variable fonts and write report."""
    started_at = log_task(TaskName.BUILD, "Run FontBakery Google Fonts QA")
    variable_paths = expected_font_stage_paths(
        "variable",
        font_config,
        runtime_context,
        None,
    )
    missing = [path for path in variable_paths if not path.is_file()]
    if missing:
        formatted = ", ".join(str(path) for path in missing)
        raise FileNotFoundError(f"Missing variable font outputs for --qa: {formatted}")

    try:
        from fontbakery.cli import main as fontbakery_main
    except ImportError as error:
        raise BuildDependencyError(
            "FontBakery is required for --qa; install dev dependencies (for example `uv sync`)."
        ) from error

    target_report = (
        Path(report_path)
        if report_path is not None
        else Path(runtime_context.output_dir) / "report.md"
    )
    target_report.parent.mkdir(parents=True, exist_ok=True)
    argv = [
        "fontbakery",
        "check-googlefonts",
        *[
            arg
            for check_id in FONTBAKERY_EXCLUDED_CHECKS
            for arg in ("--exclude-checkid", check_id)
        ],
        "--ghmarkdown",
        str(target_report),
        *(str(path) for path in variable_paths),
    ]

    interpolatable_logger = logging.getLogger(INTERPOLATABLE_LOGGER_NAME)
    previous_log_level = interpolatable_logger.level
    interpolatable_logger.setLevel(logging.WARNING)
    original_argv = sys.argv
    try:
        sys.argv = argv
        result = fontbakery_main()
    finally:
        sys.argv = original_argv
        interpolatable_logger.setLevel(previous_log_level)

    logger.info("Saved FontBakery report to %s", target_report)
    if result:
        raise SystemExit(result)
    log_task_complete(started_at, target_report.name)
    return target_report


__all__ = ["FONTBAKERY_EXCLUDED_CHECKS", "run_googlefonts_qa"]
