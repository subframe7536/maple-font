from __future__ import annotations

import os
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from ttfautohint import ttfautohint

from scripts.font_ops.conversion import convert_to_web
from scripts.font_ops.fonttools import load_font
from scripts.font_ops.hinting import get_ttfautohint_options
from scripts.pipeline.artifacts import require_existing_files, require_unique_targets
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)
from scripts.utils.process import run_process_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


@dataclass(frozen=True)
class MonoAutohintJob:
    font_path: Path
    reference_path: Path
    output_path: Path
    font_config: ResolvedConfig


def build_mono_autohint(
    font_path: Path,
    reference_path: Path,
    output_path: Path,
    font_config: ResolvedConfig,
) -> Path:
    logger.debug("Auto-hint font: %s", output_path.name)

    font = load_font(font_path)
    try:
        head = font.table("head")
        required_flags = (1 << 2) | (1 << 3)
        if (head.flags & required_flags) == required_flags:
            in_source: dict[str, object] = {"in_file": str(font_path)}
        else:
            head.flags |= required_flags
            buffer = BytesIO()
            font.save(buffer)
            in_source = {"in_buffer": buffer.getvalue()}
    finally:
        font.close()

    tmp_path = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
    options = {
        **in_source,
        "reference_file": str(reference_path),
        "out_file": str(tmp_path),
        "windows_compatibility": True,
        # Base mono TTF default only (separate from final CJK autohint_static_font_job):
        # avoids referencing Windows blue zones absent from the fallback style's CVT.
        "fallback_scaling": True,
    }
    options.update(get_ttfautohint_options(font_config.ttfautohint_param))
    try:
        ttfautohint(**options)
        tmp_path.replace(output_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    logger.info("Saved hinted font to %s", output_path)
    return output_path


def build_mono_autohint_job(job: MonoAutohintJob) -> Path:
    set_log_task("ttf-autohint")
    return build_mono_autohint(
        job.font_path,
        job.reference_path,
        job.output_path,
        job.font_config,
    )


def build_hinted_fonts(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    font_paths: list[Path],
    executor: Executor | None = None,
) -> list[Path]:
    """Generate hinted TTF derivatives from production static TTF fonts."""
    started_at = log_task(TaskName.TTF_AUTOHINT, "Hint static TTF")
    require_existing_files(font_paths, "TTF auto-hint")
    regular_name = f"{font_config.family_name_compact}-Regular.ttf"
    reference_path = next(
        (path for path in font_paths if path.name == regular_name),
        font_paths[0].parent / regular_name,
    )
    require_existing_files([reference_path], "TTF auto-hint reference")
    jobs = [
        MonoAutohintJob(
            font_path=font_path,
            reference_path=reference_path,
            output_path=Path(runtime_context.output_ttf_hinted) / font_path.name,
            font_config=font_config,
        )
        for font_path in font_paths
    ]
    require_unique_targets(
        [job.output_path for job in jobs],
        "TTF auto-hint",
    )
    output_paths = run_process_jobs(
        font_config.pool_size,
        build_mono_autohint_job,
        jobs,
        executor,
    )
    log_task_complete(started_at, f"{len(output_paths)} fonts")
    return output_paths


def build_woff2_fonts(
    font_paths: list[Path],
    runtime_context: BuildRuntimeContext,
    executor: Executor | None = None,
) -> list[Path]:
    """Convert generated static TTF fonts to WOFF2."""
    started_at = log_task(TaskName.WOFF2, "Convert static TTF to WOFF2")
    output_paths = convert_to_web(
        font_paths,
        output_dir=runtime_context.output_woff2,
        flavor="woff2",
        executor=executor,
    )
    log_task_complete(started_at, f"{len(output_paths)} fonts")
    return output_paths


__all__ = [
    "MonoAutohintJob",
    "build_hinted_fonts",
    "build_mono_autohint",
    "build_mono_autohint_job",
    "build_woff2_fonts",
]
