"""``fonts/TTF-AutoHint``: ``fonts/TTF`` run through ttfautohint."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, Any

from ttfautohint import ttfautohint

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.hinting import get_ttfautohint_options
from scripts.pipeline import ttf
from scripts.pipeline.outputs import (
    base_inputs,
    require_files,
    require_unique,
    static_files,
    target_styles,
)
from scripts.utils.files import atomic_output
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
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout

name = "ttf-autohint"
extension = ".ttf"


def dirname(cfg: ResolvedConfig) -> str:
    return "TTF-AutoHint"


def deps(cfg: ResolvedConfig) -> tuple[str, ...]:
    return ("ttf",)


def files(cfg: ResolvedConfig, directory: Path) -> list[Path]:
    return static_files(directory, cfg.family_name_compact, cfg, extension)


def key(cfg: ResolvedConfig) -> dict[str, Any]:
    return {"ttfautohint_param": cfg.ttfautohint_param, "styles": target_styles(cfg)}


def inputs(cfg: ResolvedConfig) -> list[Path]:
    return base_inputs()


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

    options = {
        **in_source,
        "reference_file": str(reference_path),
        "windows_compatibility": True,
        # Base mono TTF default only (separate from final CJK autohint_static_font_job):
        # avoids referencing Windows blue zones absent from the fallback style's CVT.
        "fallback_scaling": True,
    }
    options.update(get_ttfautohint_options(font_config.ttfautohint_param))
    with atomic_output(output_path) as tmp_path:
        ttfautohint(**options, out_file=str(tmp_path))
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


def build(cfg: ResolvedConfig, layout: Layout, executor: Executor) -> None:
    started_at = log_task(TaskName.TTF_AUTOHINT, "Hint static TTF")
    font_paths = ttf.files(cfg, layout["ttf"])
    require_files(font_paths, "TTF auto-hint input")
    regular_name = f"{cfg.family_name_compact}-Regular.ttf"
    reference_path = next(
        (path for path in font_paths if path.name == regular_name),
        font_paths[0].parent / regular_name,
    )
    require_files([reference_path], "TTF auto-hint reference")
    jobs = [
        MonoAutohintJob(
            font_path=font_path,
            reference_path=reference_path,
            output_path=layout[name] / font_path.name,
            font_config=cfg,
        )
        for font_path in font_paths
    ]
    require_unique([job.output_path for job in jobs], "TTF auto-hint")
    layout[name].mkdir(parents=True, exist_ok=True)
    outputs = run_process_jobs(cfg.pool_size, build_mono_autohint_job, jobs, executor)
    log_task_complete(started_at, f"{len(outputs)} fonts")
