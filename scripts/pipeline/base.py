from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.font_ops.metadata import (
    fix_italic_metadata,
    set_meta_table,
    set_monospace_metadata,
    strip_name_whitespace,
)
from scripts.font_ops.metrics import verify_glyph_width
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    parse_style_name,
    sync_head_font_revision,
    update_font_names,
)
from scripts.font_ops.opentype import alias_codepoints
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.font_ops.designspace import SourceStyle


@dataclass(frozen=True)
class StaticPostprocessJob:
    input_path: str
    output_dir: str
    font_config: ResolvedConfig


@dataclass(frozen=True)
class VariablePostprocessJob:
    raw_path: str
    style: SourceStyle
    font_config: ResolvedConfig
    runtime_context: BuildRuntimeContext


def _finish_base(font: TTFont, config: ResolvedConfig, output: Path) -> Path:
    """Apply Maple-specific metadata; gftools owns STAT, fvar coordinates and dropout."""
    alias_codepoints(font, config.codepoint_alias)
    set_monospace_metadata(font)
    verify_glyph_width(font, config.get_valid_glyph_width_list(), output.name)
    sync_head_font_revision(font, config.font_version)
    set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
    return save_font_atomic(font, output)


def postprocess_static_font(
    input_path: str | Path,
    output_dir: str | Path,
    font_config: ResolvedConfig,
) -> Path:
    source_path = Path(input_path)
    logger.debug("Postprocess static font: source=%s", source_path.name)
    font = load_font(source_path)
    try:
        style_compact = source_path.stem.split("-")[-1]
        style_with_prefix_space, style_in_2, style_in_17, is_skip_subfamily, _ = (
            parse_style_name(style_name_compact=style_compact)
        )
        postscript_name = f"{font_config.family_name_compact}-{style_compact}"

        fix_italic_metadata(font, is_bold=style_in_2 in {"Bold", "Bold Italic"})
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

        if font_config.legacy_thin_weight_class:
            if style_with_prefix_space == " Thin":
                font.table("OS/2").usWeightClass = 250
            elif style_with_prefix_space == " ExtraLight":
                font.table("OS/2").usWeightClass = 275

        if "CFF " in font:
            font["CFF "].cff.topDictIndex[0].version = font_config.font_version
            for tt_only_table in ("gasp", "prep"):
                if tt_only_table in font:
                    del font[tt_only_table]

        output = Path(output_dir) / f"{postscript_name}{source_path.suffix.lower()}"
        return _finish_base(font, font_config, output)
    finally:
        font.close()


def postprocess_static_font_job(job: StaticPostprocessJob) -> Path:
    set_log_task(Path(job.input_path).suffix.removeprefix(".").lower())
    target_path = postprocess_static_font(
        job.input_path,
        job.output_dir,
        job.font_config,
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
        normalize_googlefonts_variable_names(font, italic=is_italic)
        output = Path(job.runtime_context.output_variable) / output_name
        _finish_base(font, job.font_config, output)
        logger.info("Saved variable font to %s", output)
        return output
    finally:
        font.close()
