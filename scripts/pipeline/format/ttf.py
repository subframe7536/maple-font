"""Static TrueType output."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scripts.font_ops.names import parse_style_name, update_font_names
from scripts.pipeline.format.compiled_base import Compiled
from scripts.pipeline.outputs import base_key, target_styles

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.font_ops.fonttools import TTFont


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

    def output_name(self, raw: Path) -> str:
        if self.cfg.googlefonts:
            return raw.name
        style = raw.stem.rsplit("-", 1)[-1]
        return f"{self.cfg.family_name_compact}-{style}{raw.suffix}"

    def update_metadata(self, font: TTFont, raw: Path) -> None:
        cfg = self.cfg
        style = raw.stem.rsplit("-", 1)[-1]
        suffix, subfamily, preferred, skip, _ = parse_style_name(style)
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
