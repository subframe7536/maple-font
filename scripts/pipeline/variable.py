"""``fonts/Variable``: the variable fonts (regular and italic)."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    update_font_names,
)
from scripts.pipeline.compile import finish_font
from scripts.pipeline.outputs import base_inputs, base_key, variable_files
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.font_ops.designspace import SourceStyle

name = "variable"


def dirname(cfg: ResolvedConfig) -> str:
    return "Variable"


def deps(cfg: ResolvedConfig) -> tuple[str, ...]:
    return ()


def files(cfg: ResolvedConfig, directory: Path) -> list[Path]:
    return variable_files(directory, cfg.family_name_compact)


def key(cfg: ResolvedConfig) -> dict[str, Any]:
    return {"base": base_key(cfg)}


def inputs(cfg: ResolvedConfig) -> list[Path]:
    return base_inputs()


def jobs(cfg: ResolvedConfig, directory: Path, raw: list[Path]) -> list[partial[Path]]:
    """One post-processing job per raw gftools font."""
    return [
        partial(
            postprocess,
            path,
            "italic" if path.stem == "italic" else "regular",
            directory,
            cfg,
        )
        for path in raw
    ]


def postprocess(
    raw_path: Path, style: SourceStyle, directory: Path, cfg: ResolvedConfig
) -> Path:
    set_log_task("variable")
    logger.debug("Postprocess variable font: source=%s", raw_path.name)
    is_italic = style == "italic"
    file_name = cfg.family_name_compact + ("-Italic" if is_italic else "")
    style_name = "Italic" if is_italic else "Regular"
    font = load_font(raw_path)
    try:
        update_font_names(
            font=font,
            font_config=cfg,
            family_name=cfg.family_name,
            style_name=style_name,
            full_name=f"{cfg.family_name} {style_name}",
            postscript_name=f"{cfg.family_name_compact}-{style_name}",
            is_skip_subfamily=True,
            variable=True,
        )
        normalize_googlefonts_variable_names(font, italic=is_italic)
        output = directory / f"{file_name}[wght].ttf"
        finish_font(font, cfg, output)
        logger.info("Saved variable font to %s", output)
        return output
    finally:
        font.close()
