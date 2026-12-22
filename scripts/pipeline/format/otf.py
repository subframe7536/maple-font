"""``fonts/OTF``: static OpenType (CFF) fonts, named and tidied like the TTFs."""

from __future__ import annotations

from scripts.pipeline.format.ttf import Ttf


class Otf(Ttf):
    name = "otf"
    extension = ".otf"

    def dirname(self) -> str:
        return "OTF"
