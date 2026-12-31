"""Merge a static CJK base into Maple's static fonts, style by style."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import save_font_atomic
from scripts.font_ops.hinting import AutoHintJob, hint_loaded_font
from scripts.font_ops.merge import merge_ttfonts_with_transform
from scripts.pipeline.format.cjk.base import CJKBaseResolver
from scripts.pipeline.format.cjk.output import CJKOutput
from scripts.pipeline.format.cjk.postprocess import (
    build_cjk_width_transform_spec,
    get_core_static_font_styles,
    get_static_style_name,
    postprocess_cjk_extended_static_font,
)
from scripts.pipeline.paths import static_base_name, target_styles
from scripts.utils.logging import TaskName, log_task, logger
from scripts.utils.process import run_process_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.pipeline.output import Layout


@dataclass(frozen=True)
class CJKStaticMergeJob:
    entry: ResolvedCJKBuildEntry
    style_compact: str
    core_path: str
    cjk_base_path: str
    output_dir: str
    font_config: ResolvedConfig
    locale_suffix: str
    is_nf: bool
    is_nf_propo: bool
    autohint_params: dict[str, Any] | None = None


def merge_job(job: CJKStaticMergeJob) -> Path:
    logger.debug(
        "Merge cached CJK static font: locale=%s, style=%s",
        job.entry.display_name,
        job.style_compact,
    )
    transform_spec = (
        None
        if job.entry.build_config.narrowed_glyph_width_config
        else build_cjk_width_transform_spec(job.font_config, job.entry.common_options)
    )
    font, fused_transform = merge_ttfonts_with_transform(
        base_font_path=job.core_path,
        extra_font_path=job.cjk_base_path,
        remove_extra_overlaps=True,
        transform_config=transform_spec,
    )
    try:
        postscript_name = postprocess_cjk_extended_static_font(
            font,
            job.entry,
            job.font_config,
            job.style_compact,
            job.locale_suffix,
            is_nf=job.is_nf,
            is_nf_propo=job.is_nf_propo,
            skip_cjk_transform=fused_transform,
        )
        output_path = Path(job.output_dir) / f"{postscript_name}.ttf"
        if job.autohint_params is not None:
            hint_loaded_font(
                font, AutoHintJob(str(output_path), dict(job.autohint_params))
            )
        else:
            save_font_atomic(font, output_path)
        log_task(TaskName.CJK, task_label=job.entry.locale_name.lower()).info(
            "Saved CJK static font to %s", output_path
        )
        return output_path
    finally:
        font.close()


def load_cjk_static_fonts(directory: Path, prefix: str) -> dict[str, Path]:
    """Style name -> font path for every CJK static base font in ``directory``."""
    if not directory.is_dir():
        return {}
    fonts: dict[str, Path] = {}
    for path in sorted(directory.glob("*.ttf")):
        style = get_static_style_name(path, prefix)
        if style:
            fonts[style] = path
    return fonts


class CJKStatic(CJKOutput):
    mode = "static"

    def dirname(self) -> str:
        return self.locale

    def deps(self) -> tuple[str, ...]:
        return ("nf",) if self.nf else (static_base_name(self.cfg),)

    def files(self, directory: Path) -> list[Path]:
        return self.static_paths(directory, self.prefix())

    def key(self) -> dict[str, Any]:
        options = self.entry.common_options
        return {
            **super().key(),
            "styles": target_styles(self.cfg),
            "ttfautohint_param": self.cfg.ttfautohint_param
            if options.use_hinted
            else None,
        }

    @classmethod
    def merge_locale(
        cls,
        cfg: ResolvedConfig,
        layout: Layout,
        executor: Executor,
        outputs: list[CJKOutput],
    ) -> int:
        entry = outputs[0].entry
        styles = target_styles(cfg)

        # Each profile merges into either the Nerd Font or the plain Maple static fonts.
        profiles: list[tuple[CJKOutput, ResolvedConfig, list[tuple[str, Path]]]] = []
        for out in outputs:
            profile_cfg = cfg
            if out.nf:
                symbol = cfg.get_nf_variant().symbol
                profile_cfg = deepcopy(cfg)
                profile_cfg.identity.family_name = f"{cfg.family_name} {symbol}"
                profile_cfg.identity.family_name_compact = (
                    f"{cfg.family_name_compact}-{symbol}"
                )
            base_dir = layout["nf"] if out.nf else layout[static_base_name(cfg)]
            core_fonts = get_core_static_font_styles(
                base_dir, profile_cfg.family_name_compact, styles
            )
            if not core_fonts:
                raise FileNotFoundError(
                    f"Missing static input fonts for {entry.locale_name}"
                )
            profiles.append((out, profile_cfg, core_fonts))

        required = sorted({style for _, _, fonts in profiles for style, _ in fonts})
        base = CJKBaseResolver(
            cfg, executor, cache=outputs[0].cache, memo=outputs[0].memo
        ).resolve_static_base(entry, required)
        cjk_fonts = load_cjk_static_fonts(base.static_dir, base.static_file_prefix)
        missing = [style for style in required if style not in cjk_fonts]
        if missing:
            raise FileNotFoundError(
                f"Resolved {entry.locale_name} static CJK base from {base.source_kind}, "
                f"but style(s) are missing: {', '.join(missing)}"
            )
        logger.debug(
            "Use cached CJK static fonts: locale=%s, source=%s, path=%s",
            entry.display_name,
            base.source_kind,
            base.static_dir,
        )

        autohint = (
            dict(cfg.ttfautohint_param) if entry.common_options.use_hinted else None
        )
        jobs: list[CJKStaticMergeJob] = []
        for out, profile_cfg, core_fonts in profiles:
            output_dir = layout[out.name]
            output_dir.mkdir(parents=True, exist_ok=True)
            jobs.extend(
                CJKStaticMergeJob(
                    entry=entry,
                    style_compact=style,
                    core_path=str(core_path),
                    cjk_base_path=str(cjk_fonts[style]),
                    output_dir=str(output_dir),
                    font_config=profile_cfg,
                    locale_suffix=out.locale,
                    is_nf=out.nf,
                    is_nf_propo=out.is_nf_propo,
                    autohint_params=autohint,
                )
                for style, core_path in core_fonts
            )
        run_process_jobs(cfg.pool_size, merge_job, jobs, executor)
        return len(jobs)
