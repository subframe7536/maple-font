"""``fonts/NF`` (or ``NFMono`` / ``NFPropo``): static Nerd Font builds of Maple."""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import partial
from os import makedirs
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import TTFont, save_font_atomic
from scripts.font_ops.merge import merge_ttfonts
from scripts.font_ops.metadata import sync_ribbi_style_metadata
from scripts.font_ops.metrics import adjust_line_height, verify_glyph_width
from scripts.font_ops.names import parse_style_name, update_font_names
from scripts.pipeline.format.nerd_font.source import (
    asset_inputs,
    build_nf_by_font_patcher,
    build_nf_by_prebuild_nerd_font,
    ensure_cached_nf_base,
    ensure_font_patcher_available,
)
from scripts.pipeline.output import Output
from scripts.pipeline.paths import (
    read_vertical_metric,
    require_files,
    require_unique,
    static_base_name,
    static_paths,
    target_styles,
)
from scripts.utils.logging import (
    log_task_complete,
    logger,
    nerd_font_log,
)
from scripts.utils.process import run_process_jobs

if TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.output import Layout


@dataclass(frozen=True)
class NerdFontBuildJob:
    font_path: Path
    output_path: Path
    use_font_patcher: bool
    font_config: ResolvedConfig
    cached_nf_base: Path | None = None


def build_nf(
    font_path: Path,
    output_path: Path,
    load_source: Callable[[Path, ResolvedConfig], TTFont],
    use_font_patcher: bool,
    font_config: ResolvedConfig,
) -> Path:
    logger.debug(
        "Build Nerd Font variant: source=%s, suffix=%s",
        font_path.name,
        font_config.get_nf_variant().suffix,
    )
    font = load_source(font_path, font_config)
    try:
        style_compact = font_path.stem.rsplit("-", 1)[-1]
        (
            style_prefix,
            legacy_style,
            preferred_style,
            skip_subfamily,
            is_italic,
        ) = parse_style_name(style_name_compact=style_compact)
        sync_ribbi_style_metadata(
            font,
            is_bold=legacy_style in {"Bold", "Bold Italic"},
            is_italic=is_italic,
        )
        symbol = font_config.get_nf_variant().symbol
        postscript_name = f"{font_config.family_name_compact}-{symbol}-{style_compact}"
        update_font_names(
            font=font,
            font_config=font_config,
            family_name=f"{font_config.family_name} {symbol}{style_prefix}",
            style_name=legacy_style,
            full_name=f"{font_config.family_name} {symbol} {preferred_style}",
            postscript_name=postscript_name,
            is_skip_subfamily=skip_subfamily,
            preferred_family_name=f"{font_config.family_name} {symbol}",
            preferred_style_name=preferred_style,
            nerd_font=True,
        )
        if font_config.line_height != 1:
            adjust_line_height(font, font_config.line_height, read_vertical_metric())
        if font_config.get_nf_suffix() == "Propo":
            if "post" in font:
                font.table("post").isFixedPitch = False
            if "OS/2" in font:
                panose = font.table("OS/2").panose
                panose.bProportion = 0
                panose.bSpacing = 0
        if not (use_font_patcher or font_config.get_nf_suffix() == "Propo"):
            verify_glyph_width(
                font=font,
                expect_widths=font_config.get_valid_glyph_width_list(),
                file_name=postscript_name,
            )
        save_font_atomic(font, output_path)
        nerd_font_log.info("Saved Nerd Font to %s", output_path)
    finally:
        font.close()
    return output_path


def _load_merged_nf_base(
    font_path: Path, _font_config: ResolvedConfig, *, extra_font_path: Path
) -> TTFont:
    return merge_ttfonts(
        base_font_path=str(font_path),
        extra_font_path=str(extra_font_path),
    )


def build_nf_job(job: NerdFontBuildJob) -> Path:
    if job.cached_nf_base is not None:
        load_source: Callable[[Path, ResolvedConfig], TTFont] = partial(
            _load_merged_nf_base, extra_font_path=job.cached_nf_base
        )
    else:
        load_source = (
            build_nf_by_font_patcher
            if job.use_font_patcher
            else build_nf_by_prebuild_nerd_font
        )
    return build_nf(
        job.font_path,
        job.output_path,
        load_source,
        job.use_font_patcher,
        job.font_config,
    )


class NerdFont(Output):
    """Maple with Nerd Font glyphs, built from the static TTFs."""

    name = "nf"

    def dirname(self) -> str:
        return self.cfg.get_nf_variant().directory_name

    def deps(self) -> tuple[str, ...]:
        return (static_base_name(self.cfg),)

    def files(self, directory: Path) -> list[Path]:
        cfg = self.cfg
        return self.static_paths(
            directory, f"{cfg.family_name_compact}-{cfg.get_nf_variant().symbol}"
        )

    def key(self) -> dict[str, Any]:
        return {
            "nerd_font": self.cfg.nerd_font.to_dict(include_enable=False),
            "styles": target_styles(self.cfg),
        }

    def inputs(self) -> list[Path]:
        return asset_inputs(self.cfg)

    def postprocess(self, layout: Layout, executor: Executor) -> None:
        cfg = self.cfg
        started_at = time.monotonic()
        nerd_font_log.info("Build Nerd Font outputs")
        base_dir = layout[static_base_name(cfg)]
        font_paths = static_paths(base_dir, cfg.family_name_compact, cfg)
        require_files(font_paths, "Nerd Font input")
        symbol = cfg.get_nf_variant().symbol
        use_font_patcher = cfg.uses_font_patcher()

        jobs = [
            NerdFontBuildJob(
                font_path=font_path,
                output_path=layout[self.name]
                / f"{cfg.family_name_compact}-{symbol}-{font_path.stem.rsplit('-', 1)[-1]}.ttf",
                use_font_patcher=use_font_patcher,
                font_config=cfg,
            )
            for font_path in font_paths
        ]
        require_unique([job.output_path for job in jobs], "Nerd Font")

        ensure_font_patcher_available(cfg)
        cached_nf_base: Path | None = None
        if use_font_patcher:
            seed_path = next(
                (p for p in font_paths if p.stem.endswith("-Regular")),
                font_paths[0],
            )
            cached_nf_base = ensure_cached_nf_base(seed_path, cfg)
            jobs = [
                NerdFontBuildJob(
                    font_path=job.font_path,
                    output_path=job.output_path,
                    use_font_patcher=job.use_font_patcher,
                    font_config=job.font_config,
                    cached_nf_base=cached_nf_base,
                )
                for job in jobs
            ]
        makedirs(layout[self.name], exist_ok=True)
        logger.debug(
            "Patch Nerd Font: version=%s, method=%s",
            cfg.nerd_font.version,
            "Font Patcher (cached base)" if cached_nf_base else "prebuilt base font",
        )
        outputs = run_process_jobs(cfg.pool_size, build_nf_job, jobs, executor)
        log_task_complete(started_at, f"{len(outputs)} fonts")
