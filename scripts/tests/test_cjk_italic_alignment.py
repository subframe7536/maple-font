import unittest
from copy import deepcopy
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import (
    SCALED_COMPONENT_OFFSET,
    Glyph,
    GlyphComponent,
)
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from scripts.font_ops.fonttools import (
    TTFont,
    instantiate_variable_font,
    load_font,
)
from scripts.pipeline.format.cjk.alignment import align_cjk_italic_glyphs
from scripts.tests.helpers import scratch

_IMPORTED = ("nested", "attached", "rotated", "scaled", "cjk", "empty")


def _xy_component(
    name: str, x: int, y: int, transform=None, flags: int = 0
) -> GlyphComponent:
    component = GlyphComponent()
    component.glyphName = name
    component.x = x
    component.y = y
    component.flags = flags
    if transform is not None:
        component.transform = transform
    return component


def _composite(*components: GlyphComponent) -> Glyph:
    glyph = Glyph()
    glyph.numberOfContours = -1
    glyph.components = list(components)
    return glyph


def _make_font(path: Path, upem: int, *, variable: bool = False) -> None:
    pen = TTGlyphPen(None)
    pen.moveTo((25, 10))
    pen.lineTo((100, 200))
    pen.lineTo((210, 120))
    pen.closePath()
    outline = pen.glyph()
    attached = GlyphComponent()
    attached.glyphName = "latin"
    attached.firstPt = 1
    attached.secondPt = 2
    attached.flags = 0
    glyphs = {
        ".notdef": pen.glyph(),
        # Parent sorts before its component, to exercise recursive bbox updates.
        "nested": _composite(
            _xy_component("attached", 60, 25),
            _xy_component("nf", 550, 35),
        ),
        "attached": _composite(_xy_component("cjk", 40, 200), attached),
        "rotated": _composite(_xy_component("cjk", 250, 300, ((0, -1), (1, 0)))),
        "scaled": _composite(
            _xy_component("cjk", 85, 110, ((0.5, 0), (0, 0.5)), SCALED_COMPONENT_OFFSET)
        ),
        "cjk": deepcopy(outline),
        "empty": pen.glyph(),
        "latin": deepcopy(outline),
        "nf": deepcopy(outline),
    }
    builder = FontBuilder(upem, isTTF=True)
    builder.setupGlyphOrder(list(glyphs))
    builder.setupCharacterMap({0x41: "latin", 0xE000: "nf", 0x4E00: "cjk"})
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(
        {
            name: (1200 if name in _IMPORTED else 600, getattr(glyph, "xMin", 0))
            for name, glyph in glyphs.items()
        }
    )
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Alignment", "styleName": "Italic"})
    builder.setupOS2()
    builder.setupPost()
    if variable:
        builder.setupFvar([("wght", 100, 400, 800, "Weight")], [])
        builder.setupGvar(
            {
                "cjk": [
                    TupleVariation(
                        {"wght": (-1, -1, 0)},
                        [(0, 5), (-7, 0), (13, 14), (3, 0), (13, 0), None, None],
                    ),
                    TupleVariation(
                        {"wght": (0, 1, 1)},
                        [(25, 0), None, (10, 5), (1, 0), (60, 0), None, None],
                    ),
                ],
                "rotated": [
                    TupleVariation(
                        {"wght": (0, 1, 1)},
                        [(21, 43), (3, 0), (15, 0), None, None],
                    ),
                ],
            }
        )
    builder.save(path)


class CJKItalicAlignmentTest(unittest.TestCase):
    def assert_translation(self, before: TTFont, after: TTFont, shift: int) -> None:
        glyf_before, glyf_after = before["glyf"], after["glyf"]
        hmtx_before, hmtx_after = before["hmtx"], after["hmtx"]
        for name in before.getGlyphOrder():
            with self.subTest(name=name):
                p, endpoints, flags = glyf_before[name].getCoordinates(glyf_before)
                q, new_endpoints, new_flags = glyf_after[name].getCoordinates(
                    glyf_after
                )
                expected = shift if name in _IMPORTED and p else 0
                self.assertEqual(len(q), len(p))
                for (x, y), (new_x, new_y) in zip(p, q, strict=True):
                    self.assertAlmostEqual(new_x, x + expected)
                    self.assertAlmostEqual(new_y, y)
                self.assertEqual((new_endpoints, new_flags), (endpoints, flags))
                advance, lsb = hmtx_before[name]
                self.assertEqual(hmtx_after[name], (advance, lsb + expected))
                self.assertEqual(
                    glyf_before._getPhantomPoints(name, hmtx_before.metrics),
                    glyf_after._getPhantomPoints(name, hmtx_after.metrics),
                )

    def test_moves_only_imported_outlines_at_the_font_upem(self) -> None:
        for upem, shift in ((1000, -80), (2000, -160)):
            with self.subTest(upem=upem), scratch() as tmp:
                source = Path(tmp) / "source.ttf"
                _make_font(source, upem)
                with load_font(source) as before, load_font(source) as after:
                    align_cjk_italic_glyphs(after, _IMPORTED)
                    self.assert_translation(before, after, shift)

    def test_preserves_variation_deltas_and_advances(self) -> None:
        with scratch() as tmp:
            source, shifted = Path(tmp) / "source.ttf", Path(tmp) / "shifted.ttf"
            _make_font(source, 1000, variable=True)
            with load_font(source) as font:
                align_cjk_italic_glyphs(font, _IMPORTED)
                font.save(shifted)
            with load_font(source) as before, load_font(shifted) as after:
                self.assertEqual(
                    before.getTableData("gvar"), after.getTableData("gvar")
                )
                for wght in (100, 275, 400, 630, 800):
                    with self.subTest(wght=wght):
                        location = {"wght": float(wght)}
                        original = instantiate_variable_font(before, location)
                        italic = instantiate_variable_font(after, location)
                        with original, italic:
                            self.assert_translation(original, italic, -80)
