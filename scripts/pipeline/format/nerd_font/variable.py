"""``fonts/Variable-NF`` (or ``-NFMono`` / ``-NFPropo``): variable Nerd Font builds."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import load_font, save_font_atomic
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    update_font_names,
)
from scripts.font_ops.variable import (
    drop_font_tables,
    merge_masters_into_vf,
    merge_masters_into_vf_from_paths,
    recalculate_font_metrics,
)
from scripts.pipeline.format.nerd_font.source import (
    asset_inputs,
    ensure_font_patcher_available,
    load_nerd_font_variable_source,
    nerd_font_variable_source_path,
)
from scripts.pipeline.output import Output
from scripts.pipeline.paths import (
    require_files,
    require_unique,
    static_base_name,
    static_paths,
    variable_paths,
)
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
    from scripts.pipeline.output import Layout


@dataclass(frozen=True)
class NerdFontVariableBuildJob:
    variable_path: Path
    static_source_path: Path | None
    output_path: Path
    is_italic: bool
    font_config: ResolvedConfig
    layout: Layout


def build_nf_variable_job(job: NerdFontVariableBuildJob) -> Path:
    set_log_task("nerd-font")
    logger.debug(
        "Build variable Nerd Font: source=%s, output=%s",
        job.variable_path.name,
        job.output_path,
    )
    prebuilt_nf_path = nerd_font_variable_source_path(job.font_config)
    if prebuilt_nf_path is not None:
        font, _, _ = merge_masters_into_vf_from_paths(
            job.variable_path,
            prebuilt_nf_path,
            prebuilt_nf_path,
            prebuilt_nf_path,
        )
        assert font is not None
        source = None
    else:
        font = load_font(job.variable_path, decompile=True)
        source = load_nerd_font_variable_source(
            job.font_config, job.layout, job.static_source_path
        )
    try:
        if source is not None:
            merge_masters_into_vf(font, source, source, source)
        drop_font_tables(font, ("HVAR", "VVAR"))
        recalculate_font_metrics(font)

        symbol = job.font_config.get_nf_variant().symbol
        style_name = "Italic" if job.is_italic else "Regular"
        postscript_prefix = f"{job.font_config.family_name_compact}-{symbol}"
        update_font_names(
            font=font,
            font_config=job.font_config,
            family_name=f"{job.font_config.family_name} {symbol}",
            style_name=style_name,
            full_name=f"{job.font_config.family_name} {symbol} {style_name}",
            postscript_name=f"{postscript_prefix}-{style_name}",
            is_skip_subfamily=True,
            variable=True,
        )
        normalize_googlefonts_variable_names(font, italic=job.is_italic)
        if job.font_config.get_nf_suffix() == "Propo":
            if "post" in font:
                font.table("post").isFixedPitch = False
            if "OS/2" in font:
                panose = font.table("OS/2").panose
                panose.bProportion = 0
                panose.bSpacing = 0
        save_font_atomic(font, job.output_path)
        logger.info("Saved variable Nerd Font to %s", job.output_path)
    finally:
        if source is not None:
            source.close()
        font.close()
    return job.output_path


class NerdFontVariable(Output):
    """Variable Maple with Nerd Font glyphs merged into the variable fonts."""

    name = "nf-variable"

    def dirname(self) -> str:
        return f"Variable-{self.cfg.get_nf_variant().directory_name}"

    def deps(self) -> tuple[str, ...]:
        # FontPatcher patches a static Regular and Italic, then merges them in.
        if self.cfg.uses_font_patcher():
            return ("variable", static_base_name(self.cfg))
        return ("variable",)

    def files(self, directory: Path) -> list[Path]:
        cfg = self.cfg
        return variable_paths(
            directory, f"{cfg.family_name_compact}-{cfg.get_nf_variant().symbol}"
        )

    def key(self) -> dict[str, Any]:
        return {"nerd_font": self.cfg.nerd_font.to_dict(include_enable=False)}

    def inputs(self) -> list[Path]:
        return asset_inputs(self.cfg)

    def postprocess(self, layout: Layout, executor: Executor) -> None:
        cfg = self.cfg
        started_at = log_task(TaskName.NERD_FONT, "Build variable Nerd Font outputs")
        vf_paths = variable_paths(layout["variable"], cfg.family_name_compact)
        require_files(vf_paths, "variable Nerd Font input")

        # Regular and Italic FontPatcher sources, in the same order as the variable fonts.
        static_sources: list[Path | None] = [None] * len(vf_paths)
        if cfg.uses_font_patcher():
            static_dir = layout[static_base_name(cfg)]
            statics = static_paths(static_dir, cfg.family_name_compact, cfg)
            static_sources = [
                next(path for path in statics if path.stem.endswith(f"-{style}"))
                for style in ("Regular", "Italic")
            ]
            require_files(
                [path for path in static_sources if path], "FontPatcher source"
            )

        symbol = cfg.get_nf_variant().symbol
        jobs = []
        for variable_path, static_source in zip(vf_paths, static_sources, strict=True):
            is_italic = variable_path.name.endswith("-Italic[wght].ttf")
            suffix = "-Italic" if is_italic else ""
            jobs.append(
                NerdFontVariableBuildJob(
                    variable_path=variable_path,
                    static_source_path=static_source,
                    output_path=layout[self.name]
                    / f"{cfg.family_name_compact}-{symbol}{suffix}[wght].ttf",
                    is_italic=is_italic,
                    font_config=cfg,
                    layout=layout,
                )
            )
        require_unique([job.output_path for job in jobs], "variable Nerd Font")

        ensure_font_patcher_available(cfg)
        layout[self.name].mkdir(parents=True, exist_ok=True)
        outputs = run_process_jobs(cfg.pool_size, build_nf_variable_job, jobs, executor)
        log_task_complete(started_at, f"{len(outputs)} fonts")
