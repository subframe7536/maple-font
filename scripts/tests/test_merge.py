import unittest
from pathlib import Path
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder, buildCmapSubTable
from fontTools.pens.ttGlyphPen import TTGlyphPen

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.merge import merge_ttfonts
from scripts.tests.helpers import scratch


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
    def test_vertical_metrics_require_a_complete_glyph_set(self) -> None:
        with (
            scratch() as tmp,
            patch("scripts.font_ops.merge.load_native_module", return_value=None),
        ):
            base, extra = Path(tmp) / "base.ttf", Path(tmp) / "extra.ttf"
            make_font(base, {"A": 65})
            make_font(extra, {"B": 66})
            with load_font(base) as font:
                builder = FontBuilder(font=font)
                builder.setupVerticalMetrics({".notdef": (1000, 0), "A": (1000, 50)})
                builder.setupVerticalHeader(ascent=800, descent=-200)
                vertical = Path(tmp) / "vertical.ttf"
                builder.save(vertical)
            with self.assertRaisesRegex(ValueError, "vmtx"):
                merge_ttfonts(str(vertical), str(extra))
            with merge_ttfonts(str(vertical), str(base)) as merged:
                self.assertEqual(merged["vmtx"].metrics["A"], (1000, 50))

    def test_merge_beyond_format_zero_creates_format_12(self) -> None:
        with (
            scratch() as tmp,
            patch("scripts.font_ops.merge.load_native_module", return_value=None),
        ):
            base, extra = Path(tmp) / "base.ttf", Path(tmp) / "extra.ttf"
            make_font(base, {"A": 0x41})
            make_font(extra, {"uni4E00": 0x4E00})
            with load_font(base) as font:
                font["cmap"].tables = [buildCmapSubTable({0x41: "A"}, 0, 0, 0)]
                font.save(base)
            with merge_ttfonts(str(base), str(extra)) as merged:
                cmap = merged["cmap"].getBestCmap() or {}
                self.assertEqual(cmap[0x4E00], "uni4E00")
                self.assertIn(12, [t.format for t in merged["cmap"].tables])

    def test_format_zero_cannot_encode_gid_256(self) -> None:
        with (
            scratch() as tmp,
            patch("scripts.font_ops.merge.load_native_module", return_value=None),
        ):
            base, extra, output = (
                Path(tmp) / name for name in ("base.ttf", "extra.ttf", "out.ttf")
            )
            make_font(base, {"A": 65, **{f"pad{i}": 256 + i for i in range(254)}})
            make_font(extra, {"B": 66})
            with load_font(base) as font:
                font["cmap"].tables = [buildCmapSubTable({65: "A"}, 0, 0, 0)]
                font.save(base)
            with merge_ttfonts(str(base), str(extra)) as merged:
                merged.save(output)
            with load_font(output) as font:
                self.assertEqual(font.getGlyphID((font.getBestCmap() or {})[66]), 256)
                self.assertEqual((font.getBestCmap() or {})[65], "A")

    def test_adds_only_glyphs_the_base_lacks(self) -> None:
        with scratch() as tmp:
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
        with scratch() as tmp:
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
