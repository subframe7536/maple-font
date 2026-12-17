from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.font_ops.variable_hinting import autohint_variable_han
from scripts.tests.cjk_font_fixtures import build_test_font, roundtrip_font
from scripts.utils.errors import BuildDependencyError


class VariableHintingTest(unittest.TestCase):
    def test_only_han_instructions_are_added(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            with build_test_font(root / "input.ttf", variable=True) as font:
                preserved = {
                    tag: font.getTableData(tag)
                    for tag in ("fvar", "gvar", "cmap", "hmtx")
                }
                self.assertEqual(autohint_variable_han(font), 1)
                with roundtrip_font(font, root / "output.ttf") as output:
                    for tag, data in preserved.items():
                        self.assertEqual(output.getTableData(tag), data, tag)
                    glyphs = output.table("glyf")
                    bytecode = glyphs["cjk"].program.getBytecode()
                    self.assertTrue(bytecode)
                    assembly = glyphs["cjk"].program.getAssembly()
                    self.assertLess(
                        next(
                            i
                            for i, op in enumerate(assembly)
                            if op.startswith("SVTCA[0]")
                        ),
                        next(
                            i
                            for i, op in enumerate(assembly)
                            if op.startswith("MPPEM[")
                        ),
                    )
                    self.assertEqual(
                        output.table("maxp").maxSizeOfInstructions, len(bytecode)
                    )
                    self.assertFalse(glyphs["box"].program.getBytecode())
                    with self.assertRaisesRegex(BuildDependencyError, "existing hints"):
                        autohint_variable_han(output)

    def test_rejects_static_or_glyphless_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            with (
                build_test_font(root / "static.ttf") as font,
                self.assertRaisesRegex(
                    BuildDependencyError, "requires a TrueType variable font"
                ),
            ):
                autohint_variable_han(font)
            with (
                build_test_font(
                    root / "latin.ttf", variable=True, glyph_order=[".notdef", "box"]
                ) as font,
                self.assertRaisesRegex(BuildDependencyError, "no eligible Han glyphs"),
            ):
                autohint_variable_han(font)

    def test_rejects_empty_generated_bytecode(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temporary_dir,
            build_test_font(Path(temporary_dir) / "input.ttf", variable=True) as font,
            patch("scripts.font_ops.variable_hinting._alignment_program") as make,
            self.assertRaisesRegex(BuildDependencyError, "invalid program size"),
        ):
            make.return_value.getBytecode.return_value = b""
            autohint_variable_han(font)

    def test_excludes_composite_referenced_han_glyphs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            with (
                build_test_font(
                    root / "composite.ttf", variable=True, component_target="cjk"
                ) as font,
                self.assertRaisesRegex(BuildDependencyError, "no eligible Han glyphs"),
            ):
                autohint_variable_han(font)

    def test_excludes_nested_composite_components_while_hinting_standalone_han(
        self,
    ) -> None:
        from copy import deepcopy

        from fontTools.pens.ttGlyphPen import TTGlyphPen

        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            with build_test_font(
                root / "nested.ttf", variable=True, component_target="cjk"
            ) as font:
                glyf = font["glyf"]
                hmtx = font["hmtx"]
                gvar = font["gvar"].variations
                glyf["cjk.standalone"] = deepcopy(glyf["cjk"])
                hmtx["cjk.standalone"] = hmtx["cjk"]
                gvar["cjk.standalone"] = deepcopy(gvar["cjk"])

                outer_pen = TTGlyphPen(glyf.glyphs)
                outer_pen.addComponent("box.component", (1, 0, 0, 1, 0, 0))
                glyf["outer.component"] = outer_pen.glyph()
                hmtx["outer.component"] = hmtx["box.component"]
                gvar["outer.component"] = []

                font.setGlyphOrder(
                    [*font.getGlyphOrder(), "cjk.standalone", "outer.component"]
                )
                for subtable in font["cmap"].tables:
                    if subtable.isUnicode():
                        subtable.cmap[0x4E01] = "cjk.standalone"

                self.assertEqual(autohint_variable_han(font), 1)
                self.assertFalse(glyf["cjk"].program.getBytecode())
                self.assertTrue(glyf["cjk.standalone"].program.getBytecode())

    def test_freetype_executes_generated_program_across_ppem_axes_and_weights(
        self,
    ) -> None:
        import freetype
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.ttLib.tables.TupleVariation import TupleVariation

        from scripts.font_ops.fonttools import load_font

        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            control_path = root / "control.ttf"
            hinted_path = root / "hinted.ttf"

            builder = FontBuilder(1000, isTTF=True)
            pen = TTGlyphPen(None)
            # Cross a contour batch boundary. The longest bar's top crosses
            # 2.5 px at 10 ppem as the weight increases.
            bars = [(130, 249, 900), *((y, y + 40, 800) for y in range(300, 800, 100))]
            for y0, y1, right in bars:
                pen.moveTo((100, y0))
                pen.lineTo((100, y1))
                pen.lineTo((right, y1))
                pen.lineTo((right, y0))
                pen.closePath()
            han_glyph = pen.glyph()
            glyphs = {".notdef": TTGlyphPen(None).glyph(), "han": han_glyph}
            builder.setupGlyphOrder([".notdef", "han"])
            builder.setupCharacterMap({0x4E00: "han"})
            builder.setupGlyf(glyphs)
            builder.setupHorizontalMetrics({".notdef": (600, 0), "han": (1000, 100)})
            builder.setupHorizontalHeader(ascent=800, descent=-200)
            builder.setupNameTable({"familyName": "VFHint", "styleName": "Regular"})
            builder.setupOS2(
                sTypoAscender=800,
                sTypoDescender=-200,
                usWinAscent=800,
                usWinDescent=200,
            )
            builder.setupPost()
            builder.setupMaxp()
            builder.setupFvar([("wght", 100, 400, 900, "Weight")], [])
            # Nonzero Y variation deltas at heavy weight + 4 phantom points.
            deltas = [(0, 35)] * (4 * len(bars)) + [(0, 0)] * 4
            builder.setupGvar(
                {
                    ".notdef": [],
                    "han": [TupleVariation({"wght": (0.0, 1.0, 1.0)}, deltas)],
                }
            )
            builder.save(control_path)

            with load_font(control_path) as font:
                self.assertEqual(autohint_variable_han(font), 1)
                font.save(hinted_path)

            control_face = freetype.Face(str(control_path))
            hinted_face = freetype.Face(str(hinted_path))
            flags = (
                freetype.FT_LOAD_FLAGS["FT_LOAD_DEFAULT"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_NO_BITMAP"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_NO_AUTOHINT"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_PEDANTIC"]
            )

            observed_nonzero_shift = False
            for weight in (400.0, 415.0, 430.0, 700.0):
                control_face.set_var_design_coords([weight])
                hinted_face.set_var_design_coords([weight])
                for x_ppem, y_ppem in (
                    (8, 8),
                    (9, 9),
                    (10, 10),
                    (20, 20),
                    (21, 21),
                    (16, 24),
                    (24, 12),
                ):
                    control_face.set_pixel_sizes(x_ppem, y_ppem)
                    hinted_face.set_pixel_sizes(x_ppem, y_ppem)
                    control_face.load_char(chr(0x4E00), flags)
                    hinted_face.load_char(chr(0x4E00), flags)

                    ctrl_pts = list(control_face.glyph.outline.points)
                    hint_pts = list(hinted_face.glyph.outline.points)
                    self.assertEqual(
                        hinted_face.glyph.advance.x, control_face.glyph.advance.x
                    )
                    dx_set = {
                        xh - xc
                        for (xh, _), (xc, _) in zip(hint_pts, ctrl_pts, strict=True)
                    }
                    dy_set = {
                        yh - yc
                        for (_, yh), (_, yc) in zip(hint_pts, ctrl_pts, strict=True)
                    }
                    self.assertEqual(dx_set, {0})
                    self.assertEqual(len(dy_set), 1)
                    dy = next(iter(dy_set))
                    if 9 <= y_ppem <= 20:
                        # The anchor should not snap between opposite shifts at half pixels.
                        phase = ctrl_pts[1][1] % 64
                        distance = min(phase, 64 - phase)
                        expected = min(distance, 8, 32 - distance)
                        self.assertEqual(dy, -expected if phase < 32 else expected)
                        if dy != 0:
                            observed_nonzero_shift = True
                    else:
                        self.assertEqual(dy, 0)

            self.assertTrue(observed_nonzero_shift)
