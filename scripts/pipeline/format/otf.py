"""Static OpenType/CFF output."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ufo2ft.fontInfoData import normalizeNameForPostscript

from scripts.pipeline.format.ttf import Ttf

if TYPE_CHECKING:
    from pathlib import Path


class Otf(Ttf):
    name = "otf"

    def update_metadata(self, font, raw: Path) -> None:
        super().update_metadata(font, raw)
        cff = font.table("CFF ").cff
        top = cff.topDictIndex[0]
        style = raw.stem.rsplit("-", 1)[-1]
        family = self.cfg.family_name
        cff.fontNames[0] = normalizeNameForPostscript(f"{family}-{style}")
        top.FamilyName = family
        top.FullName = f"{family} {top.FullName.removeprefix('Maple Mono ')}"
        top.version = self.cfg.font_version
        # gftools also adds TrueType dropout tables to its CFF output.
        for tag in ("gasp", "prep"):
            if tag in font:
                del font[tag]
