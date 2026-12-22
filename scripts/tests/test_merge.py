import tempfile
import unittest
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.merge import merge_ttfonts


def make_font(path: Path, glyphs: dict[str, int]) -> None:
    """A tiny TrueType font with one square glyph per name, mapped from the given codepoints."""
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((500, 500))
    pen.lineTo((500, 0))
    pen.closePath()
    square = pen.glyph()
    order = [".notdef", *glyphs]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(dict(zip(glyphs.values(), glyphs, strict=True)))
    builder.setupGlyf(dict.fromkeys(order, square))
    builder.setupHorizontalMetrics(dict.fromkeys(order, (600, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "T", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.save(path)


class MergeTtfontsTest(unittest.TestCase):
    def test_adds_only_glyphs_the_base_lacks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base, extra = Path(tmp) / "base.ttf", Path(tmp) / "extra.ttf"
            make_font(base, {"A": 0x41})
            make_font(extra, {"A": 0x41, "uni4E00": 0x4E00})
            with load_font(base) as before:
                before_count = len(before.getGlyphOrder())
            merged = merge_ttfonts(str(base), str(extra))
            try:
                cmap = merged["cmap"].getBestCmap() or {}
                self.assertEqual(cmap[0x41], "A")
                self.assertEqual(cmap[0x4E00], "uni4E00")
                self.assertEqual(len(merged.getGlyphOrder()), before_count + 1)
            finally:
                merged.close()

    def test_rejects_mismatched_units_per_em(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base, extra = Path(tmp) / "base.ttf", Path(tmp) / "extra.ttf"
            make_font(base, {"A": 0x41})
            make_font(extra, {"B": 0x42})
            with load_font(extra, decompile=True) as font:
                font.table("head").unitsPerEm = 2048
                font.save(extra)
            with self.assertRaises(ValueError):
                merge_ttfonts(str(base), str(extra))


if __name__ == "__main__":
    unittest.main()
