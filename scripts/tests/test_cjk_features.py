from __future__ import annotations

import unittest
from io import BytesIO
from pathlib import Path
from typing import Any

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from fontTools.ttLib.tables._g_v_a_r import TupleVariation, table__g_v_a_r
from fontTools.ttLib.tables.otTables import VarIdxMap

from scripts.cjk.feature_filter import CNFeatureFilter
from scripts.cjk.postprocess import freeze_base_variable_feature
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.variable import freeze_variable_gsub_features
from scripts.pipeline.format.cjk.variable import _merge_gsub_table
from scripts.tests.helpers import ROOT, scratch
from scripts.tests.test_merge import make_font


def _make_square(size: int) -> Any:
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, size))
    pen.lineTo((size, size))
    pen.lineTo((size, 0))
    pen.closePath()
    return pen.glyph()


def _make_vf_font(path: Path) -> None:
    order = [".notdef", "a", "a.alt"]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({0x61: "a"})
    builder.setupGlyf(
        {
            ".notdef": _make_square(500),
            "a": _make_square(400),
            "a.alt": _make_square(600),
        }
    )
    builder.setupHorizontalMetrics(
        {".notdef": (600, 0), "a": (600, 0), "a.alt": (700, 0)}
    )
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "T", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.save(path)


class CNFeatureFilterTest(unittest.TestCase):
    def test_drops_disabled_feature_while_keeping_shared_lookup(self) -> None:
        source = """
feature cv99 {
    lookup shared_punc {
        sub a by a.alt;
        sub missing_g by a.alt;
    } shared_punc;
    sub a by a.alt;
} cv99;

feature locl {
    script hani;
    language ZHT;
    lookup shared_punc;
} locl;
"""
        filtered = CNFeatureFilter({"a", "a.alt"}, {"cv99"})(source)
        self.assertNotIn("feature cv99", filtered)
        self.assertIn("lookup shared_punc", filtered)
        self.assertIn("feature locl", filtered)
        self.assertNotIn("missing_g", filtered)


class CJKVariableGsubTest(unittest.TestCase):
    def test_freeze_lazy_font_preserves_implicit_advance_map(self) -> None:
        path = ROOT / "woff2/variable/MapleMono[wght]-VF.woff2"
        output = BytesIO()
        with TTFont(path, lazy=True) as font:
            source = font.getGlyphID("Z.cv10")
            original = font["glyf"]["Zeta"].getCoordinates(font["glyf"])[0].copy()
            freeze_variable_gsub_features(font, font, {"cv10"})
            font.flavor = None
            font.save(output)
        with TTFont(output) as frozen:
            self.assertEqual(
                frozen["glyf"]["Zeta"].getCoordinates(frozen["glyf"])[0], original
            )
            mapping = frozen["HVAR"].table.AdvWidthMap.mapping
            self.assertEqual(mapping["Z"], source)
            self.assertEqual(set(mapping), set(frozen.getGlyphOrder()))
            self.assertEqual(len(frozen["hmtx"].metrics), len(mapping))

    def test_preserve_features_with_live_glyph_dependencies(self) -> None:
        cases = [
            (
                "shared GSUB",
                "lookup shared { sub A by B; sub B by C; } shared; feature cv01 { lookup shared; } cv01; feature cv02 { lookup shared; } cv02;",
            ),
            (
                "GPOS",
                "feature cv01 { sub A by B; } cv01; feature kern { pos B C -100; } kern;",
            ),
            (
                "live GSUB",
                "feature cv01 { sub A by B; } cv01; feature liga { sub B C by A; } liga;",
            ),
            (
                "live GSUB",
                "feature cv01 { sub A by B; } cv01; feature calt { sub B' C by A; } calt;",
            ),
            ("contextual", "feature cv01 { sub A by B; sub B' C by A; } cv01;"),
        ]
        with scratch() as tmp:
            path = Path(tmp) / "layout.ttf"
            make_font(path, {"A": 65, "B": 66, "C": 67})
            for reason, rules in cases:
                with self.subTest(reason=reason), load_font(path) as font:
                    addOpenTypeFeaturesFromString(font, rules)
                    font["hmtx"].metrics["B"] = (700, 0)
                    before = font.getTableData("GSUB")
                    with self.assertLogs("scripts", level="WARNING") as logs:
                        freeze_variable_gsub_features(font, font, {"cv01"})
                    self.assertIn(reason, logs.output[0])
                    self.assertEqual(before, font.getTableData("GSUB"))
                    self.assertEqual(font["hmtx"].metrics["A"], (600, 0))

    def test_freeze_expands_short_explicit_hvar_map(self) -> None:
        path = ROOT / "woff2/variable/MapleMono[wght]-VF.woff2"
        with TTFont(path) as font:
            order = font.getGlyphOrder()
            vm = VarIdxMap()
            vm.mapping = {order[0]: 7}
            font["HVAR"].table.AdvWidthMap = vm
            freeze_variable_gsub_features(font, font, {"cv10"})
            mapping = font["HVAR"].table.AdvWidthMap.mapping
            self.assertEqual(mapping["Z"], 7)
            self.assertEqual(mapping[order[-1]], 7)
            self.assertEqual(set(mapping), set(font.getGlyphOrder()))

    def test_merge_gsub_and_freeze_copies_glyf_hmtx_and_gvar(self) -> None:
        with scratch() as tmp:
            font_path = Path(tmp) / "vf.ttf"
            _make_vf_font(font_path)
            with load_font(font_path, decompile=True) as target:
                gvar = table__g_v_a_r()
                delta = TupleVariation(
                    {"wght": (0.0, 1.0, 1.0)},
                    [(10, 0), (10, 10), (0, 10), (0, 0), None, None, None, None],
                )
                gvar.variations = {".notdef": [], "a": [], "a.alt": [delta]}
                target["gvar"] = gvar

                cn_font = TTFont(recalcTimestamp=False)
                try:
                    cn_font.setGlyphOrder(target.getGlyphOrder())
                    addOpenTypeFeaturesFromString(
                        cn_font,
                        "feature cv99 { sub a by a.alt; } cv99;",
                    )
                    _merge_gsub_table(target, cn_font)
                    freeze_variable_gsub_features(target, cn_font, {"cv99"})
                finally:
                    cn_font.close()

                self.assertEqual(target["hmtx"].metrics["a"], (700, 0))
                self.assertEqual(len(target["gvar"].variations["a"]), 1)
                self.assertIn("GSUB", target)

    def test_freeze_base_variable_feature_bakes_cv99(self) -> None:
        with scratch() as tmp:
            font_path = Path(tmp) / "vf_tc.ttf"
            builder = FontBuilder(1000, isTTF=True)
            builder.setupGlyphOrder([".notdef", "uniFF0C", "uniFF0C.tw"])
            builder.setupCharacterMap({0xFF0C: "uniFF0C"})
            builder.setupGlyf(
                {
                    ".notdef": _make_square(500),
                    "uniFF0C": _make_square(200),
                    "uniFF0C.tw": _make_square(400),
                }
            )
            builder.setupHorizontalMetrics(
                {
                    ".notdef": (1200, 0),
                    "uniFF0C": (1200, 200),
                    "uniFF0C.tw": (1200, 500),
                }
            )
            builder.setupHorizontalHeader(ascent=800, descent=-200)
            builder.setupNameTable({"familyName": "T", "styleName": "Regular"})
            builder.setupOS2()
            builder.setupPost()
            builder.save(font_path)
            with load_font(font_path, decompile=True) as target:
                gvar = table__g_v_a_r()
                delta = TupleVariation(
                    {"wght": (0.0, 1.0, 1.0)},
                    [(12, 0), (12, 12), (0, 12), (0, 0), None, None, None, None],
                )
                gvar.variations = {".notdef": [], "uniFF0C": [], "uniFF0C.tw": [delta]}
                target["gvar"] = gvar

                freeze_base_variable_feature(target, "cv99")

                self.assertEqual(target["hmtx"].metrics["uniFF0C"], (1200, 500))
                self.assertEqual(len(target["gvar"].variations["uniFF0C"]), 1)

    def test_freeze_variable_gsub_handles_cycles_swaps_and_detach(self) -> None:
        with scratch() as tmp:
            font_path = Path(tmp) / "vf_cycle.ttf"
            builder = FontBuilder(1000, isTTF=True)
            builder.setupGlyphOrder([".notdef", "Z", "Z.alt", "A", "B"])
            builder.setupCharacterMap({ord("Z"): "Z", ord("A"): "A", ord("B"): "B"})
            comp = Glyph()
            comp.numberOfContours = -1
            child = GlyphComponent()
            child.glyphName = "Z"
            child.x = 10
            child.y = 0
            child.flags = 0x0002
            comp.components = [child]
            builder.setupGlyf(
                {
                    ".notdef": _make_square(500),
                    "Z": _make_square(300),
                    "Z.alt": comp,
                    "A": _make_square(200),
                    "B": _make_square(400),
                }
            )
            builder.setupHorizontalMetrics(
                {
                    ".notdef": (500, 0),
                    "Z": (500, 0),
                    "Z.alt": (600, 10),
                    "A": (500, 0),
                    "B": (700, 20),
                }
            )
            builder.setupHorizontalHeader(ascent=800, descent=-200)
            builder.setupNameTable({"familyName": "T", "styleName": "Regular"})
            builder.setupOS2()
            builder.setupPost()
            builder.save(font_path)
            with load_font(font_path, decompile=True) as font:
                gvar = table__g_v_a_r()
                z_delta = TupleVariation(
                    {"wght": (0.0, 1.0, 1.0)},
                    [(10, 0), (10, 0), (0, 0), (0, 0), None, None, None, None],
                )
                alt_delta = TupleVariation(
                    {"wght": (0.0, 1.0, 1.0)},
                    [(25, 0), None, None, None, None],
                )
                gvar.variations = {
                    ".notdef": [],
                    "Z": [z_delta],
                    "Z.alt": [alt_delta],
                    "A": [],
                    "B": [],
                }
                font["gvar"] = gvar

                addOpenTypeFeaturesFromString(
                    font,
                    "feature cv10 { sub Z by Z.alt; sub A by B; sub B by A; } cv10;",
                )

                freeze_variable_gsub_features(font, font, {"cv10"})

                z_glyph = font["glyf"]["Z"]
                self.assertTrue(z_glyph.isComposite())
                private_name = z_glyph.components[0].glyphName
                self.assertNotEqual(private_name, "Z")
                self.assertIn(private_name, font.getGlyphOrder())
                self.assertEqual(font["hmtx"].metrics["Z"], (600, 10))
                self.assertEqual(font["hmtx"].metrics["A"], (700, 20))
                self.assertEqual(font["hmtx"].metrics["B"], (500, 0))
                self.assertEqual(
                    font["gvar"].variations["Z"][0].coordinates[0], (25, 0)
                )
                self.assertEqual(
                    font["gvar"].variations[private_name][0].coordinates[0], (10, 0)
                )
                self.assertEqual(
                    font["GSUB"]
                    .table.FeatureList.FeatureRecord[0]
                    .Feature.LookupListIndex,
                    [],
                )


if __name__ == "__main__":
    unittest.main()
