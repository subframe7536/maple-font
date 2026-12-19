from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.metadata import (
    apply_unhinted_dropout_control,
    fix_italic_metadata,
    set_meta_table,
    set_monospace_metadata,
    strip_name_whitespace,
)
from scripts.font_ops.metrics import adjust_line_height, verify_glyph_width
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    parse_style_name,
    sync_head_font_revision,
    update_font_names,
)
from scripts.font_ops.opentype import (
    add_ital_axis_to_stat,
    add_weight_axis_values_to_stat,
    alias_codepoints,
    normalize_googlefonts_stat,
)
from scripts.pipeline.artifacts import is_target_style_file
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import create_process_executor, run_process_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.font_ops.designspace import SourceStyle
    from scripts.pipeline.sources import FontmakeBuildContext


@dataclass(frozen=True)
class StaticPostprocessJob:
    input_path: str
    output_dir: str
    font_config: ResolvedConfig
    runtime_context: BuildRuntimeContext


@dataclass(frozen=True)
class VariablePostprocessJob:
    raw_path: str
    style: SourceStyle
    font_config: ResolvedConfig
    runtime_context: BuildRuntimeContext


def postprocess_static_font(
    input_path: str | Path,
    output_dir: str | Path,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> Path:
    source_path = Path(input_path)
    logger.debug("Postprocess static font: source=%s", source_path.name)
    font = load_font(source_path)
    try:
        is_ttf = source_path.suffix.lower() == ".ttf"

        style_compact = source_path.stem.split("-")[-1]
        style_with_prefix_space, style_in_2, style_in_17, is_skip_subfamily, _ = (
            parse_style_name(style_name_compact=style_compact)
        )
        postscript_name = f"{font_config.family_name_compact}-{style_compact}"

        fix_italic_metadata(font, is_bold=style_in_2 in {"Bold", "Bold Italic"})
        set_monospace_metadata(font)
        strip_name_whitespace(font)

        update_font_names(
            font=font,
            font_config=font_config,
            family_name=font_config.family_name + style_with_prefix_space,
            style_name=style_in_2,
            full_name=f"{font_config.family_name} {style_in_17}",
            postscript_name=postscript_name,
            is_skip_subfamily=is_skip_subfamily,
            preferred_family_name=font_config.family_name,
            preferred_style_name=style_in_17,
        )

        # Optional legacy weight class override for Thin and ExtraLight static fonts.
        # When enabled (legacy_thin_weight_class=True): uses OS/2.usWeightClass 250 (Thin) and 275 (ExtraLight).
        # When disabled (default): uses spec-compliant values 100 (Thin) and 200 (ExtraLight).
        if font_config.legacy_thin_weight_class:
            if style_with_prefix_space == " Thin":
                font.table("OS/2").usWeightClass = 250
            elif style_with_prefix_space == " ExtraLight":
                font.table("OS/2").usWeightClass = 275

        if font_config.line_height != 1:
            adjust_line_height(
                font,
                font_config.line_height,
                runtime_context.resolved_vertical_metric,
            )

        alias_codepoints(font, font_config.codepoint_alias)
        verify_glyph_width(
            font=font,
            expect_widths=font_config.get_valid_glyph_width_list(),
            file_name=postscript_name,
        )

        if not is_ttf:
            font["CFF "].cff.topDictIndex[0].version = font_config.font_version
            for tt_only_table in ("gasp", "prep"):
                if tt_only_table in font:
                    del font[tt_only_table]

        sync_head_font_revision(font, font_config.font_version)
        set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
        if is_ttf:
            apply_unhinted_dropout_control(font)

        target_dir = Path(output_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / f"{postscript_name}{source_path.suffix.lower()}"
        temp_path = target_path.with_name(f".{target_path.name}.tmp")
        try:
            font.save(temp_path)
            temp_path.replace(target_path)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
    finally:
        font.close()
    return target_path


def postprocess_static_font_job(job: StaticPostprocessJob) -> Path:
    set_log_task(Path(job.input_path).suffix.removeprefix(".").lower())
    target_path = postprocess_static_font(
        job.input_path,
        job.output_dir,
        job.font_config,
        job.runtime_context,
    )
    logger.info("Saved static font to %s", target_path)
    return target_path


def postprocess_variable_font_job(job: VariablePostprocessJob) -> Path:
    """Postprocess one variable font after parallel compilation."""
    set_log_task("variable")
    raw_path = Path(job.raw_path)
    logger.debug("Postprocess variable font: source=%s", raw_path.name)
    is_italic = job.style == "italic"
    file_name = job.font_config.family_name_compact
    if is_italic:
        file_name += "-Italic"
    output_name = f"{file_name}[wght].ttf"
    font = load_font(raw_path)
    try:
        style_name = "Italic" if is_italic else "Regular"
        postscript_name = f"{job.font_config.family_name_compact}-{style_name}"
        update_font_names(
            font=font,
            font_config=job.font_config,
            family_name=job.font_config.family_name,
            style_name=style_name,
            full_name=f"{job.font_config.family_name} {style_name}",
            postscript_name=postscript_name,
            is_skip_subfamily=True,
            variable=True,
        )
        add_weight_axis_values_to_stat(font, italic=is_italic)
        if is_italic:
            add_ital_axis_to_stat(font)
        alias_codepoints(font, job.font_config.codepoint_alias)
        set_monospace_metadata(font)
        verify_glyph_width(
            font=font,
            expect_widths=job.font_config.get_valid_glyph_width_list(),
            file_name=output_name,
        )
        sync_head_font_revision(font, job.font_config.font_version)
        normalize_googlefonts_stat(font, italic=is_italic)
        normalize_googlefonts_variable_names(font, italic=is_italic)
        set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
        apply_unhinted_dropout_control(font)
        output_dir = Path(job.runtime_context.output_variable)
        output_dir.mkdir(parents=True, exist_ok=True)
        variable_path = output_dir / output_name
        temp_path = variable_path.with_name(f".{variable_path.name}.tmp")
        try:
            font.save(temp_path)
            temp_path.replace(variable_path)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
        logger.info("Saved variable font to %s", variable_path)
    finally:
        font.close()
    return variable_path


def build_variable_fonts(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    context: FontmakeBuildContext,
    executor: Executor | None = None,
) -> list[Path]:
    """Postprocess all compiled variable outputs in parallel."""
    jobs = [
        VariablePostprocessJob(
            raw_path=str(context.raw_variable_dir / f"{source.style}.ttf"),
            style=source.style,
            font_config=font_config,
            runtime_context=runtime_context,
        )
        for source in context.sources
    ]
    if executor is None:
        with create_process_executor(
            max_workers=len(jobs), fallback_to_threads=True
        ) as process_executor:
            return list(process_executor.map(postprocess_variable_font_job, jobs))
    return list(executor.map(postprocess_variable_font_job, jobs))


def build_static_fonts(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    context: FontmakeBuildContext,
    build_format: Literal["ttf", "otf"],
    target_styles: list[str] | None,
    executor: Executor | None = None,
) -> list[Path]:
    """Postprocess one compiled static output format."""
    output_dir = Path(
        runtime_context.output_ttf
        if build_format == "ttf"
        else runtime_context.output_otf
    )
    raw_dir = context.raw_ttf_dir if build_format == "ttf" else context.raw_otf_dir
    static_jobs = [
        StaticPostprocessJob(
            input_path=str(font_path),
            output_dir=str(output_dir),
            font_config=font_config,
            runtime_context=runtime_context,
        )
        for font_path in sorted(raw_dir.glob(f"*.{build_format}"))
        if is_target_style_file(font_path.name, target_styles)
    ]
    return run_process_jobs(
        font_config.pool_size,
        postprocess_static_font_job,
        static_jobs,
        executor,
    )


__all__ = [
    "StaticPostprocessJob",
    "VariablePostprocessJob",
    "build_static_fonts",
    "build_variable_fonts",
    "postprocess_static_font",
    "postprocess_static_font_job",
    "postprocess_variable_font_job",
]
