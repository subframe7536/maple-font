"""Variable font output."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    update_font_names,
)
from scripts.pipeline.format.compiled_base import Compiled
from scripts.pipeline.output import base_key
from scripts.pipeline.paths import variable_paths

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.font_ops.fonttools import TTFont


class Variable(Compiled):
    name = "variable"

    def dirname(self) -> str:
        return "Variable"

    def files(self, directory: Path) -> list[Path]:
        return variable_paths(directory, self.cfg.family_name_compact)

    def key(self) -> dict[str, Any]:
        return {"base": base_key(self.cfg)}

    def output_name(self, raw: Path) -> str:
        suffix = "-Italic" if raw.stem == "italic" else ""
        return f"{self.cfg.family_name_compact}{suffix}[wght].ttf"

    def update_metadata(self, font: TTFont, raw: Path) -> None:
        cfg = self.cfg
        italic = raw.stem == "italic"
        style = "Italic" if italic else "Regular"
        # Keep the compiler's name IDs when rewriting instance PostScript names.
        # Otherwise the naming helper would add new IDs and leave the old names.
        if "fvar" in font:
            instance_ps_ids = {
                instance.postscriptNameID for instance in font["fvar"].instances
            }
            for record in font["name"].names:
                if record.nameID in instance_ps_ids and record.nameID >= 256:
                    value = record.toUnicode()
                    if value.startswith("MapleMono-"):
                        record.string = f"{cfg.family_name_compact}-{value.removeprefix('MapleMono-')}"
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
        font.table("OS/2").usWeightClass = cfg.weight_mapping["regular"]
