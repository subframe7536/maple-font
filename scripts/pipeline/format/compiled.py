"""Variable, TTF and OTF outputs from the shared gftools build."""

from __future__ import annotations

import shutil
from abc import abstractmethod
from functools import partial
from typing import TYPE_CHECKING, Any

from scripts.font_ops.fonttools import load_font, save_font_atomic
from scripts.font_ops.metadata import set_meta_table
from scripts.font_ops.metrics import verify_glyph_width
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    parse_style_name,
    sync_head_font_revision,
    update_font_names,
)
from scripts.font_ops.opentype import alias_codepoints
from scripts.pipeline.compile import raw_products
from scripts.pipeline.outputs import Output, base_key, target_styles, variable_files
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import run_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.font_ops.fonttools import TTFont
    from scripts.pipeline.outputs import Layout


class Compiled(Output):
    compiled = True

    def build(self, layout: Layout, executor: Executor) -> None:
        directory = layout[self.name]
        directory.mkdir(parents=True, exist_ok=True)
        inputs = raw_products(self.cfg, [self.name])[self.name]
        run_jobs(executor, partial(self.postprocess, directory=directory), inputs)

    def output_name(self, raw: Path) -> str:
        return raw.name

    @abstractmethod
    def update_metadata(self, font: TTFont, raw: Path) -> None: ...

    def postprocess(self, raw: Path, directory: Path) -> Path:
        cfg = self.cfg
        set_log_task(self.name)
        output = directory / self.output_name(raw)
        if cfg.googlefonts:
            shutil.copyfile(raw, output)
        else:
            with load_font(raw) as font:
                self.update_metadata(font, raw)
                if cfg.codepoint_alias:
                    alias_codepoints(font, cfg.codepoint_alias)
                # gftools 0.9.97 already emits fixed pitch, PANOSE 2/9, fsType 0
                # and correct average/max advances, including scaled widths.
                verify_glyph_width(font, cfg.get_valid_glyph_width_list(), output.name)
                sync_head_font_revision(font, cfg.font_version)
                set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
                save_font_atomic(font, output)
        logger.info("Saved %s font to %s", self.name, output)
        return output


class Variable(Compiled):
    name = "variable"

    def dirname(self) -> str:
        return "Variable"

    def files(self, directory: Path) -> list[Path]:
        return variable_files(directory, self.cfg.family_name_compact)

    def key(self) -> dict[str, Any]:
        return {"base": base_key(self.cfg)}

    def output_name(self, raw: Path) -> str:
        suffix = "-Italic" if raw.stem == "italic" else ""
        return f"{self.cfg.family_name_compact}{suffix}[wght].ttf"

    def update_metadata(self, font: TTFont, raw: Path) -> None:
        # A custom family also changes the variation prefix and instance names.
        cfg = self.cfg
        italic = raw.stem == "italic"
        style = "Italic" if italic else "Regular"
        update_font_names(
            font,
            cfg,
            family_name=cfg.family_name,
            style_name=style,
            full_name=f"{cfg.family_name} {style}",
            postscript_name=f"{cfg.family_name_compact}-{style}",
            variable=True,
        )
        normalize_googlefonts_variable_names(font, italic=italic)
        # The default face must agree with the mapped fvar and STAT coordinates.
        font.table("OS/2").usWeightClass = cfg.weight_mapping["regular"]


class Ttf(Compiled):
    name = "ttf"

    def dirname(self) -> str:
        return self.name.upper()

    def files(self, directory: Path) -> list[Path]:
        return self.static_files(
            directory, self.cfg.family_name_compact, f".{self.name}"
        )

    def key(self) -> dict[str, Any]:
        return {"base": base_key(self.cfg), "styles": target_styles(self.cfg)}

    def update_metadata(self, font: TTFont, raw: Path) -> None:
        cfg = self.cfg
        style = raw.stem.rsplit("-", 1)[-1]
        suffix, subfamily, preferred, skip, _ = parse_style_name(style)
        # task.py designspace supplies the style links, italic angle and caret slope.
        update_font_names(
            font,
            cfg,
            family_name=cfg.family_name + suffix,
            style_name=subfamily,
            full_name=f"{cfg.family_name} {preferred}",
            postscript_name=f"{cfg.family_name_compact}-{style}",
            is_skip_subfamily=skip,
            preferred_family_name=cfg.family_name,
            preferred_style_name=preferred,
        )
        weight = style.removesuffix("Italic").lower() or "regular"
        weight_class = cfg.weight_mapping[weight]
        if cfg.legacy_thin_weight_class and weight in {"thin", "extralight"}:
            weight_class = 250 if weight == "thin" else 275
        font.table("OS/2").usWeightClass = weight_class


class Otf(Ttf):
    name = "otf"

    def update_metadata(self, font: TTFont, raw: Path) -> None:
        super().update_metadata(font, raw)
        font["CFF "].cff.topDictIndex[0].version = self.cfg.font_version
        # gftools also adds TrueType dropout tables to its CFF output.
        for tag in ("gasp", "prep"):
            if tag in font:
                del font[tag]
