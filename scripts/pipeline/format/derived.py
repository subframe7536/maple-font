"""AutoHint and WOFF2 outputs derived from unhinted static TrueType fonts."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, Any

from ttfautohint import ttfautohint

from scripts.font_ops.conversion import convert_to_web
from scripts.font_ops.fonttools import load_font
from scripts.font_ops.hinting import get_ttfautohint_options
from scripts.pipeline.format.compiled import Ttf
from scripts.pipeline.outputs import (
    Output,
    require_files,
    require_unique,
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


@dataclass(frozen=True)
class HintJob:
    font_path: Path
    reference_path: Path
    output_path: Path
    cfg: ResolvedConfig


def hint_font(job: HintJob) -> Path:
    """Hint one font against the Regular reference. Module-level for process pools."""
    set_log_task("ttf-autohint")
    logger.debug("Auto-hint font: %s", job.output_path.name)

    font = load_font(job.font_path)
    try:
        head = font.table("head")
        required_flags = (1 << 2) | (1 << 3)
        if (head.flags & required_flags) == required_flags:
            source: dict[str, object] = {"in_file": str(job.font_path)}
        else:
            head.flags |= required_flags
            buffer = BytesIO()
            font.save(buffer)
            source = {"in_buffer": buffer.getvalue()}
    finally:
        font.close()

    options = {
        **source,
        "reference_file": str(job.reference_path),
        "windows_compatibility": True,
        # Base mono TTF default only (separate from final CJK autohint_static_font_job):
        # avoids referencing Windows blue zones absent from the fallback style's CVT.
        "fallback_scaling": True,
    }
    options.update(get_ttfautohint_options(job.cfg.ttfautohint_param))
    with atomic_output(job.output_path) as temporary:
        ttfautohint(**options, out_file=str(temporary))
    logger.info("Saved hinted font to %s", job.output_path)
    return job.output_path


class TtfAutohint(Output):
    name = "ttf-autohint"

    def dirname(self) -> str:
        return "TTF-AutoHint"

    def deps(self) -> tuple[str, ...]:
        return ("ttf",)

    def files(self, directory: Path) -> list[Path]:
        return self.static_files(directory, self.cfg.family_name_compact)

    def key(self) -> dict[str, Any]:
        return {
            "ttfautohint_param": self.cfg.ttfautohint_param,
            "styles": target_styles(self.cfg),
        }

    def build(self, layout: Layout, executor: Executor) -> None:
        cfg = self.cfg
        started_at = log_task(TaskName.TTF_AUTOHINT, "Hint static TTF")
        fonts = Ttf(cfg).files(layout["ttf"])
        require_files(fonts, "TTF auto-hint input")
        reference = next(
            (
                font
                for font in fonts
                if font.name == f"{cfg.family_name_compact}-Regular.ttf"
            ),
            fonts[0].parent / f"{cfg.family_name_compact}-Regular.ttf",
        )
        require_files([reference], "TTF auto-hint reference")
        jobs = [
            HintJob(font, reference, layout[self.name] / font.name, cfg)
            for font in fonts
        ]
        require_unique([job.output_path for job in jobs], "TTF auto-hint")
        layout[self.name].mkdir(parents=True, exist_ok=True)
        hinted = run_process_jobs(cfg.pool_size, hint_font, jobs, executor)
        log_task_complete(started_at, f"{len(hinted)} fonts")


class Woff2(Output):
    name = "woff2"

    def dirname(self) -> str:
        return "Woff2"

    def deps(self) -> tuple[str, ...]:
        return ("ttf",)

    def files(self, directory: Path) -> list[Path]:
        return self.static_files(directory, self.cfg.family_name_compact, ".woff2")

    def key(self) -> dict[str, Any]:
        return {"styles": target_styles(self.cfg)}

    def build(self, layout: Layout, executor: Executor) -> None:
        started_at = log_task(TaskName.WOFF2, "Convert static TTF to WOFF2")
        fonts = Ttf(self.cfg).files(layout["ttf"])
        require_files(fonts, "WOFF2 input")
        converted = convert_to_web(
            fonts, output_dir=layout[self.name], flavor="woff2", executor=executor
        )
        log_task_complete(started_at, f"{len(converted)} fonts")
