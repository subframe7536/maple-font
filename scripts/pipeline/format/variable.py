"""``fonts/Variable``: the variable fonts (regular and italic)."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    update_font_names,
)
from scripts.pipeline.outputs import Output, base_key, variable_files
from scripts.pipeline.postprocess import finish_font, postprocess_compiled
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.pipeline.outputs import Layout


class Variable(Output):
    name = "variable"
    compiled = True

    def dirname(self) -> str:
        return "Variable"

    def files(self, directory: Path) -> list[Path]:
        return variable_files(directory, self.cfg.family_name_compact)

    def key(self) -> dict[str, Any]:
        return {"base": base_key(self.cfg)}

    def build(self, layout: Layout, executor: Executor) -> None:
        postprocess_compiled(
            self.cfg, self.name, self.postprocess, layout[self.name], executor
        )

    def postprocess(self, raw_path: Path, directory: Path) -> Path:
        cfg = self.cfg
        set_log_task("variable")
        is_italic = raw_path.stem == "italic"
        file_name = cfg.family_name_compact + ("-Italic" if is_italic else "")
        output = directory / f"{file_name}[wght].ttf"
        if cfg.googlefonts:
            shutil.copyfile(raw_path, output)
            logger.info("Saved variable font to %s", output)
            return output
        logger.debug("Postprocess variable font: source=%s", raw_path.name)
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
            finish_font(cfg, font, output)
            logger.info("Saved variable font to %s", output)
            return output
        finally:
            font.close()
