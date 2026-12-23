import unittest
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

from scripts.cjk.italic import ITALIC_X_SHIFT, skew_glyphs
from scripts.font_ops.fonttools import load_font
from scripts.tests.helpers import scratch


def build_test_font(path: Path) -> None:
    """Create a minimal TrueType font containing simple and composite glyphs."""
    pen = TTGlyphPen(None)
    pen.moveTo((100, 0))
    pen.lineTo((100, 500))
    pen.lineTo((500, 500))
    pen.lineTo((500, 0))
    pen.closePath()
    box = pen.glyph()

    composite = Glyph()
    composite.numberOfContours = -1
    component = GlyphComponent()
    component.glyphName = "box"
    component.x = 10
    component.y = 20
    component.flags = 0x2
    composite.components = [component]

    order = [".notdef", "box", "box.component"]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({0x4E2D: "box", 0x56FD: "box.component"})
    builder.setupGlyf({".notdef": Glyph(), "box": box, "box.component": composite})
    builder.setupHorizontalMetrics(
        {".notdef": (1200, 0), "box": (1200, 100), "box.component": (1200, 110)}
    )
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "T", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.save(path)


class CJKItalicSkewTest(unittest.TestCase):
    def test_skew_applies_default_left_shift_of_80(self) -> None:
        self.assertEqual(ITALIC_X_SHIFT, -80)
        with scratch() as tmp:
            root = Path(tmp)
            unshifted_path = root / "unshifted.ttf"
            shifted_path = root / "shifted.ttf"
            build_test_font(unshifted_path)
            build_test_font(shifted_path)

            with (
                load_font(unshifted_path, decompile=True) as unshifted,
                load_font(shifted_path, decompile=True) as shifted,
            ):
                skew_glyphs(unshifted, 10, x_shift=0)
                skew_glyphs(shifted, 10)

                unshifted_coords = list(unshifted["glyf"]["box"].coordinates)
                shifted_coords = list(shifted["glyf"]["box"].coordinates)
                self.assertEqual(
                    shifted_coords,
                    [(x - 80, y) for x, y in unshifted_coords],
                )

                for glyph_name in ("box", "box.component"):
                    unshifted_glyph = unshifted["glyf"][glyph_name]
                    shifted_glyph = shifted["glyf"][glyph_name]
                    unshifted_glyph.recalcBounds(unshifted["glyf"])
                    shifted_glyph.recalcBounds(shifted["glyf"])

                    adv_unshifted, lsb_unshifted = unshifted["hmtx"].metrics[glyph_name]
                    adv_shifted, lsb_shifted = shifted["hmtx"].metrics[glyph_name]
                    self.assertEqual(adv_shifted, 1200)
                    self.assertEqual(adv_shifted, adv_unshifted)
                    self.assertEqual(lsb_shifted, shifted_glyph.xMin)
                    self.assertEqual(lsb_shifted, lsb_unshifted - 80)
                    self.assertEqual(shifted_glyph.xMin, unshifted_glyph.xMin - 80)
                    self.assertEqual(shifted_glyph.xMax, unshifted_glyph.xMax - 80)


if __name__ == "__main__":
    unittest.main()
