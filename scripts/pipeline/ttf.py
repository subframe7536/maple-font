"""``fonts/TTF``: static TrueType fonts."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.metadata import fix_italic_metadata, strip_name_whitespace
from scripts.font_ops.names import parse_style_name, update_font_names
from scripts.pipeline.compile import finish_font
from scripts.pipeline.outputs import base_inputs, base_key, static_files, target_styles
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig

name = "ttf"
extension = ".ttf"


def dirname(cfg: ResolvedConfig) -> str:
    return "TTF"


def deps(cfg: ResolvedConfig) -> tuple[str, ...]:
    return ()


def files(cfg: ResolvedConfig, directory: Path) -> list[Path]:
    return static_files(directory, cfg.family_name_compact, cfg, extension)


def key(cfg: ResolvedConfig) -> dict[str, Any]:
    return {"base": base_key(cfg), "styles": target_styles(cfg)}


def inputs(cfg: ResolvedConfig) -> list[Path]:
    return base_inputs()


def jobs(cfg: ResolvedConfig, directory: Path, raw: list[Path]) -> list[partial[Path]]:
    """One post-processing job per raw gftools font."""
    return [partial(postprocess, path, directory, cfg) for path in raw]


def postprocess(input_path: Path, directory: Path, cfg: ResolvedConfig) -> Path:
    """Name and tidy one static font. ``otf.py`` uses this too."""
    set_log_task(input_path.suffix.removeprefix(".").lower())
    logger.debug("Postprocess static font: source=%s", input_path.name)
    font = load_font(input_path)
    try:
        style_compact = input_path.stem.split("-")[-1]
        style_with_prefix_space, style_in_2, style_in_17, is_skip_subfamily, _ = (
            parse_style_name(style_name_compact=style_compact)
        )
        postscript_name = f"{cfg.family_name_compact}-{style_compact}"

        fix_italic_metadata(font, is_bold=style_in_2 in {"Bold", "Bold Italic"})
        strip_name_whitespace(font)
        update_font_names(
            font=font,
            font_config=cfg,
            family_name=cfg.family_name + style_with_prefix_space,
            style_name=style_in_2,
            full_name=f"{cfg.family_name} {style_in_17}",
            postscript_name=postscript_name,
            is_skip_subfamily=is_skip_subfamily,
            preferred_family_name=cfg.family_name,
            preferred_style_name=style_in_17,
        )

        if cfg.legacy_thin_weight_class:
            if style_with_prefix_space == " Thin":
                font.table("OS/2").usWeightClass = 250
            elif style_with_prefix_space == " ExtraLight":
                font.table("OS/2").usWeightClass = 275

        if "CFF " in font:
            font["CFF "].cff.topDictIndex[0].version = cfg.font_version
            for tt_only_table in ("gasp", "prep"):
                if tt_only_table in font:
                    del font[tt_only_table]

        output = directory / f"{postscript_name}{input_path.suffix.lower()}"
        finish_font(font, cfg, output)
        logger.info("Saved static font to %s", output)
        return output
    finally:
        font.close()
