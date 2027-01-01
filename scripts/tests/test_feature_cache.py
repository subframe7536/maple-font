from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

from fontTools.ttLib.tables._n_a_m_e import table__n_a_m_e

from scripts.feature.apply import fonts as apply_fonts
from scripts.font_ops.fonttools import TTFont

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig


def _make_sample_font(glyph_order: list[str]) -> TTFont:
    font = TTFont(recalcTimestamp=False)
    font.setGlyphOrder(glyph_order)
    name = table__n_a_m_e()
    name.setName("Maple Mono", 1, 3, 1, 0x409)
    font["name"] = name
    return font


def _make_config(*, normal: bool = False) -> ResolvedConfig:
    return cast(
        "ResolvedConfig",
        SimpleNamespace(
            apply_fea_file=False,
            feature=SimpleNamespace(normal=normal, normal_implied=[]),
            infinite_arrow=True,
            remove_tag_liga=False,
            custom_tag=[],
            enable_ligature=True,
            feature_freeze={"cv35": "0", "cv46": "0", "calt": "1"},
        ),
    )


class FeatureCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        apply_fonts._COMPILED_FEATURE_CACHE.clear()

    def tearDown(self) -> None:
        apply_fonts._COMPILED_FEATURE_CACHE.clear()

    def test_compiled_feature_cache_reuses_identical_key_and_separates_normal(
        self,
    ) -> None:
        glyphs = [".notdef", "a", "b"]
        fea_source = "feature calt { sub a by b; } calt;\n"
        cfg_default = _make_config(normal=False)
        cfg_normal = _make_config(normal=True)

        with (
            patch.object(
                apply_fonts,
                "prepare_feature_source",
                return_value=apply_fonts.PreparedFeatureSource(fea_source, ()),
            ) as prep_mock,
            patch.object(
                apply_fonts,
                "addOpenTypeFeaturesFromString",
                wraps=apply_fonts.addOpenTypeFeaturesFromString,
            ) as compile_mock,
        ):
            f1 = _make_sample_font(glyphs)
            f2 = _make_sample_font(glyphs)
            f3 = _make_sample_font(glyphs)
            try:
                apply_fonts.apply_binary_features(
                    cfg_default, f1, ".", is_italic=False, is_cn=True, fea_path=""
                )
                apply_fonts.apply_binary_features(
                    cfg_default, f2, ".", is_italic=False, is_cn=True, fea_path=""
                )
                apply_fonts.apply_binary_features(
                    cfg_normal, f3, ".", is_italic=False, is_cn=True, fea_path=""
                )

                self.assertEqual(prep_mock.call_count, 2)
                self.assertEqual(compile_mock.call_count, 2)
                self.assertEqual(
                    f1["GSUB"].compile(f1),
                    f2["GSUB"].compile(f2),
                )
            finally:
                f1.close()
                f2.close()
                f3.close()


if __name__ == "__main__":
    unittest.main()
