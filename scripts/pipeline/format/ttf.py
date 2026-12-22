"""``fonts/TTF``: static TrueType fonts."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.metadata import fix_italic_metadata, strip_name_whitespace
from scripts.font_ops.names import parse_style_name, update_font_names
from scripts.pipeline.outputs import Output, base_key, target_styles
from scripts.pipeline.postprocess import finish_font, postprocess_compiled
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.pipeline.outputs import Layout


class Ttf(Output):
    name = "ttf"
    compiled = True
    extension = ".ttf"

    def dirname(self) -> str:
        return "TTF"

    def files(self, directory: Path) -> list[Path]:
        return self.static_files(
            directory, self.cfg.family_name_compact, self.extension
        )

    def key(self) -> dict[str, Any]:
        return {"base": base_key(self.cfg), "styles": target_styles(self.cfg)}

    def build(self, layout: Layout, executor: Executor) -> None:
        postprocess_compiled(
            self.cfg, self.name, self.postprocess, layout[self.name], executor
        )

    def postprocess(self, raw_path: Path, directory: Path) -> Path:
        cfg = self.cfg
        set_log_task(raw_path.suffix.removeprefix(".").lower())
        style_compact = raw_path.stem.split("-")[-1]
        postscript_name = f"{cfg.family_name_compact}-{style_compact}"
        output = directory / f"{postscript_name}{raw_path.suffix.lower()}"
        if cfg.googlefonts:
            shutil.copyfile(raw_path, output)
            logger.info("Saved static font to %s", output)
            return output
        logger.debug("Postprocess static font: source=%s", raw_path.name)
        font = load_font(raw_path)
        try:
            style_with_prefix_space, style_in_2, style_in_17, is_skip_subfamily, _ = (
                parse_style_name(style_name_compact=style_compact)
            )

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

            finish_font(cfg, font, output)
            logger.info("Saved static font to %s", output)
            return output
        finally:
            font.close()
