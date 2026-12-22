from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_v_a_r import TupleVariation, table__g_v_a_r

from scripts.font_ops.fonttools import TTFont, load_font
from scripts.pipeline.format.cjk.feature_filter import CNFeatureFilter
from scripts.pipeline.format.cjk_variable import (
    _freeze_variable_cjk_features,
    _merge_gsub_table,
)
from scripts.tests.helpers import scratch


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
                    _freeze_variable_cjk_features(target, cn_font, {"cv99"})
                finally:
                    cn_font.close()

                self.assertEqual(target["hmtx"].metrics["a"], (700, 0))
                self.assertEqual(len(target["gvar"].variations["a"]), 1)
                self.assertIn("GSUB", target)


if __name__ == "__main__":
    unittest.main()
