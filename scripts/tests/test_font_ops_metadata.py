from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

from scripts.cjk.config import (
    CJKBuildConfig,
    CJKNarrowedGlyphWidthRule,
    CJKSourceConfig,
)
from scripts.cjk.postprocess import finalize_static_font_instance
from scripts.cjk.presets import build_preset_config, get_preset
from scripts.cjk.static import (
    apply_cjk_meta_table,
    apply_cjk_width_transform,
    postprocess_cjk_extended_static_font,
    resolve_cjk_meta_params,
    resolve_narrowed_glyph_widths,
    verify_cjk_widths,
)
from scripts.cjk.variable import update_italic_metadata
from scripts.config.base import (
    CJKCommonBuildOptions,
    ResolvedCJKBuildEntry,
    ResolvedConfig,
)
from scripts.font_ops.fonttools import MetaTable, TTFont, load_font
from scripts.font_ops.glyph_transform import (
    change_glyph_width_or_scale,
)
from scripts.font_ops.metadata import (
    OBLIQUE_BIT,
    apply_unhinted_dropout_control,
    fix_italic_metadata,
    set_meta_table,
    sync_ribbi_style_metadata,
)
from scripts.font_ops.names import (
    is_ribbi_bold,
    normalize_googlefonts_variable_names,
    sync_head_font_revision,
)
from scripts.font_ops.opentype import (
    add_ital_axis_to_stat,
    add_weight_axis_values_to_stat,
    normalize_googlefonts_stat,
)
from scripts.pipeline.cjk_outputs import _update_cjk_variable_names
from scripts.pipeline.nerd_fonts import build_nf
from scripts.pipeline.qa import run_googlefonts_qa
from scripts.tests.cjk_font_fixtures import (
    build_test_font,
    glyph_coordinates,
    roundtrip_font,
)
from scripts.tests.pipeline_fixtures import (
    make_custom_entry,
    make_font_config,
    make_runtime_context,
)

USE_TYPO_METRICS_BIT = 7


def _build_ribbi_test_font(
    path: Path,
    *,
    italic_angle_deg: float = 0.0,
    fs_selection: int = 0xC0,
    mac_style: int = 0x00,
    weight_class: int = 400,
) -> TTFont:
    pen = TTGlyphPen(None)
    skew = math.tan(math.radians(italic_angle_deg))
    for x0, y0, x1, y1 in (
        (100, 0, 180, 700),
        (420, 0, 500, 700),
        (180, 320, 420, 390),
    ):
        pen.moveTo((round(x0 + y0 * skew), y0))
        pen.lineTo((round(x1 + y0 * skew), y0))
        pen.lineTo((round(x1 + y1 * skew), y1))
        pen.lineTo((round(x0 + y1 * skew), y1))
        pen.closePath()
    glyph_h = pen.glyph()

    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "H"])
    builder.setupCharacterMap({0x0048: "H"})
    builder.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "H": glyph_h})
    builder.setupHorizontalMetrics({".notdef": (600, 0), "H": (600, 100)})
    builder.setupHorizontalHeader(ascent=1020, descent=-300)
    builder.setupNameTable(
        {
            "familyName": "Maple Mono",
            "styleName": "Regular",
            "uniqueFontIdentifier": "Maple Mono Regular",
            "fullName": "Maple Mono Regular",
            "psName": "MapleMono-Regular",
        }
    )
    builder.setupOS2(
        version=4,
        usWeightClass=weight_class,
        fsSelection=fs_selection,
        sTypoAscender=1020,
        sTypoDescender=-300,
        usWinAscent=1020,
        usWinDescent=300,
    )
    builder.setupPost()
    builder.setupMaxp()
    builder.setupHead(macStyle=mac_style, created=2082844800, modified=2082844800)
    path.parent.mkdir(parents=True, exist_ok=True)
    builder.font.recalcTimestamp = False
    builder.save(path)
    return load_font(path)


class FontMetadataTest(unittest.TestCase):
    def test_set_meta_table_replaces_script_language_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font = build_test_font(Path(tmp) / "Fixture.ttf")
            try:
                set_meta_table(font, "Old", "Old")
                set_meta_table(font, "Latn", "Latn, Cyrl, Grek")

                meta = cast("MetaTable", font["meta"])
                self.assertEqual(
                    meta.data,
                    {"dlng": "Latn", "slng": "Latn, Cyrl, Grek"},
                )
            finally:
                font.close()

    def test_cjk_meta_table_keeps_code_page_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font = build_test_font(Path(tmp) / "Fixture.ttf")
            try:
                apply_cjk_meta_table(font, "Latn, Hans", 1 << 18)

                self.assertEqual(font.table("OS/2").ulCodePageRange1, 1 << 18)
                self.assertEqual(
                    cast("MetaTable", font["meta"]).data,
                    {"dlng": "Latn, Hans", "slng": "Latn, Hans"},
                )
            finally:
                font.close()

    def test_resolve_cjk_meta_params_supports_custom_language_and_disable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            custom_entry = make_custom_entry("HK")
            custom_entry.common_options = CJKCommonBuildOptions(fix_meta_table=True)
            custom_entry.build_config = CJKBuildConfig(
                source=custom_entry.build_config.source,
                locale_name="HK",
                language="Latn, Hant",
            )
            self.assertEqual(
                resolve_cjk_meta_params(custom_entry), ("Latn, Hant", None)
            )

            font = build_test_font(Path(tmp) / "Custom.ttf")
            try:
                original_code_page = font.table("OS/2").ulCodePageRange1
                language_tag, code_page_range1 = resolve_cjk_meta_params(custom_entry)
                apply_cjk_meta_table(font, language_tag, code_page_range1)
                self.assertEqual(
                    font.table("OS/2").ulCodePageRange1, original_code_page
                )
                self.assertEqual(
                    cast("MetaTable", font["meta"]).data,
                    {"dlng": "Latn, Hant", "slng": "Latn, Hant"},
                )
            finally:
                font.close()

            override_entry = make_custom_entry("HK")
            override_entry.common_options = CJKCommonBuildOptions(
                fix_meta_table=True,
                language="Latn, Jpan",
            )
            override_entry.build_config = custom_entry.build_config
            self.assertEqual(
                resolve_cjk_meta_params(override_entry), ("Latn, Jpan", None)
            )

            disabled_entry = make_custom_entry("HK")
            disabled_entry.common_options = CJKCommonBuildOptions(fix_meta_table=False)
            disabled_entry.build_config = custom_entry.build_config
            self.assertEqual(resolve_cjk_meta_params(disabled_entry), (None, None))

    @staticmethod
    def _rect_glyph(x0: int, y0: int, x1: int, y1: int):
        pen = TTGlyphPen(None)
        pen.moveTo((x0, y0))
        pen.lineTo((x1, y0))
        pen.lineTo((x1, y1))
        pen.lineTo((x0, y1))
        pen.closePath()
        return pen.glyph()

    @staticmethod
    def _make_synthetic_ttf(
        path: Path,
        glyphs: dict[str, Any],
        metrics: dict[str, tuple[int, int]],
        cmap: dict[int, str],
        glyph_order: list[str] | None = None,
    ) -> TTFont:
        builder = FontBuilder(1000, isTTF=True)
        builder.setupGlyphOrder(glyph_order or list(glyphs.keys()))
        builder.setupCharacterMap(cmap)
        builder.setupGlyf(glyphs)
        builder.setupHorizontalMetrics(metrics)
        builder.setupHorizontalHeader(ascent=900, descent=-200)
        builder.setupNameTable({"familyName": "Maple Test", "styleName": "Regular"})
        builder.setupOS2()
        builder.setupPost(isFixedPitch=True)
        os2 = cast("Any", builder.font["OS/2"])
        os2.panose.bProportion = 9
        builder.font.recalcTimestamp = False
        builder.save(path)
        return load_font(path)

    def _build_width_and_composite_font(self, path: Path) -> TTFont:
        rect_glyph = self._rect_glyph

        glyph_order = [
            ".notdef",
            "A",
            "markZero",
            "uni4E00",
            "uni4E01",
            "uni4E02",
            "uni4E03",
            "uniAC00",
            "uniAC01",
            "uniAC02",
            "uni3001",
            "quoteleft.full",
        ]
        glyphs: dict[str, Any] = {
            ".notdef": rect_glyph(50, 0, 550, 700),
            "A": rect_glyph(50, 0, 550, 700),
            "markZero": rect_glyph(500, 750, 700, 850),
            "uni4E00": rect_glyph(100, 100, 1100, 800),
            "uniAC00": rect_glyph(150, 100, 1050, 800),
            "uni3001": rect_glyph(100, 100, 300, 300),
            "quoteleft.full": rect_glyph(300, 400, 900, 700),
        }
        # Same-target composite: uni4E01 -> uni4E00 (offset x=50, y=20)
        comp = TTGlyphPen(glyphs)
        comp.addComponent("uni4E00", (1, 0, 0, 1, 50, 20))
        glyphs["uni4E01"] = comp.glyph()

        # Nested composite (same target): uni4E02 -> uni4E01 (offset x=25, y=10)
        comp = TTGlyphPen(glyphs)
        comp.addComponent("uni4E01", (1, 0, 0, 1, 25, 10))
        glyphs["uni4E02"] = comp.glyph()

        # Composite with zero-width component: uni4E03 -> uni4E00 + markZero
        comp = TTGlyphPen(glyphs)
        comp.addComponent("uni4E00", (1, 0, 0, 1, 0, 0))
        comp.addComponent("markZero", (1, 0, 0, 1, 0, 0))
        glyphs["uni4E03"] = comp.glyph()

        # Different-target composite: uniAC01 (Hangul 900) -> uni4E00 (Hanzi 1000)
        comp = TTGlyphPen(glyphs)
        comp.addComponent("uni4E00", (1, 0, 0, 1, 50, 0))
        glyphs["uniAC01"] = comp.glyph()

        # Same-target Hangul composite: uniAC02 (Hangul 900) -> uniAC00 (Hangul 900)
        comp = TTGlyphPen(glyphs)
        comp.addComponent("uniAC00", (1, 0, 0, 1, 30, 0))
        glyphs["uniAC02"] = comp.glyph()

        return self._make_synthetic_ttf(
            path,
            glyphs=glyphs,
            metrics={
                ".notdef": (600, 50),
                "A": (600, 50),
                "markZero": (0, 500),
                "uni4E00": (1200, 100),
                "uni4E01": (1200, 150),
                "uni4E02": (1200, 175),
                "uni4E03": (1200, 100),
                "uniAC00": (1200, 150),
                "uniAC01": (1200, 150),
                "uniAC02": (1200, 180),
                "uni3001": (1200, 100),
                "quoteleft.full": (1200, 300),
            },
            cmap={
                0x0041: "A",
                0x0301: "markZero",
                0x4E00: "uni4E00",
                0x4E01: "uni4E01",
                0x4E02: "uni4E02",
                0x4E03: "uni4E03",
                0xAC00: "uniAC00",
                0xAC01: "uniAC01",
                0xAC02: "uniAC02",
                0xAC03: "uniAC00",  # Alias codepoint sharing glyph with 0xAC00
                0x3001: "uni3001",
                0x2018: "quoteleft.full",
            },
            glyph_order=glyph_order,
        )

    @staticmethod
    def _run_cjk_width_pipeline(
        font: TTFont,
        font_config: ResolvedConfig,
        common_options: CJKCommonBuildOptions,
        rules: tuple[CJKNarrowedGlyphWidthRule, ...] = (),
        file_name: str = "test",
    ) -> dict[str, int]:
        expected = resolve_narrowed_glyph_widths(
            font, font_config, common_options, rules
        )
        skip_verify = apply_cjk_width_transform(
            font,
            font_config,
            common_options,
            glyph_target_widths=expected or None,
        )
        verify_cjk_widths(
            font,
            font_config,
            file_name,
            skip_verify,
            common_options.narrow,
            expected_custom_widths=expected or None,
        )
        return expected

    def test_width_modes_with_cjk_narrow_and_monospace_metadata(self) -> None:
        kr_rules = (CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),)
        unmatched_rules = (
            CJKNarrowedGlyphWidthRule(width=900, ranges=((0xF900, 0xF910),)),
        )
        latin_eq_rules = (
            CJKNarrowedGlyphWidthRule(width=600, ranges=((0xAC00, 0xD7A3),)),
        )
        cases = (
            # width_mode, cjk_narrow, rules, exp_latin, exp_cjk, exp_hangul, exp_fixed
            ("default", False, (), 600, 1200, 1200, True),
            ("narrow", False, (), 550, 1100, 1100, True),
            ("slim", False, (), 500, 1000, 1000, True),
            ("default", True, (), 600, 1000, 1000, False),
            ("narrow", True, (), 550, 1000, 1000, False),
            ("slim", True, (), 500, 1000, 1000, True),
            ("default", True, kr_rules, 600, 1000, 900, False),
            ("narrow", True, kr_rules, 550, 1000, 900, False),
            ("slim", True, kr_rules, 500, 1000, 900, False),
            ("slim", True, unmatched_rules, 500, 1000, 1000, True),
            ("slim", True, latin_eq_rules, 500, 1000, 600, False),
            ("narrow", True, latin_eq_rules, 550, 1000, 600, False),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for idx, (
                width_mode,
                cjk_narrow,
                rules,
                exp_latin,
                exp_cjk,
                exp_hangul,
                exp_fixed,
            ) in enumerate(cases):
                with self.subTest(idx=idx, width=width_mode, cjk_narrow=cjk_narrow):
                    font_config = ResolvedConfig()
                    font_config.feature.width = width_mode
                    font = self._build_width_and_composite_font(
                        root / f"case-{idx}.ttf"
                    )
                    try:
                        self._run_cjk_width_pipeline(
                            font,
                            font_config,
                            CJKCommonBuildOptions(narrow=cjk_narrow),
                            rules,
                            f"case-{idx}",
                        )
                        font = roundtrip_font(font, root / f"case-{idx}-out.ttf")
                        hmtx = font["hmtx"]
                        self.assertEqual(hmtx["A"][0], exp_latin)
                        self.assertEqual(hmtx["markZero"][0], 0)
                        self.assertEqual(hmtx["uni4E00"][0], exp_cjk)
                        self.assertEqual(hmtx["uniAC00"][0], exp_hangul)
                        self.assertEqual(
                            font.table("hhea").advanceWidthMax,
                            max(exp_latin, exp_cjk, exp_hangul),
                        )
                        self.assertEqual(
                            bool(font.table("post").isFixedPitch), exp_fixed
                        )
                        self.assertEqual(
                            font.table("OS/2").panose.bProportion,
                            9 if exp_fixed else 0,
                        )
                    finally:
                        font.close()

    def test_composite_geometry_bounds_lsb_and_overlapping_rules(self) -> None:
        # 0xAC00 and 0xAC03 both map to uniAC00; later rule overrides earlier rule.
        rules = (
            CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),
            CJKNarrowedGlyphWidthRule(width=850, ranges=((0xAC03, 0xAC03),)),
        )
        font_config = ResolvedConfig()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font = self._build_width_and_composite_font(root / "comp.ttf")
            try:
                self._run_cjk_width_pipeline(
                    font,
                    font_config,
                    CJKCommonBuildOptions(
                        narrow=True,
                        scale_factor=(1.0, 1.0),
                        scale_punctuation_factor=(0.8, 0.8),
                    ),
                    rules,
                )
                font = roundtrip_font(font, root / "comp-out.ttf")
                glyf = font["glyf"]
                hmtx = font["hmtx"]

                # Same-target composite & nested composite stay composite, shifted once (-100).
                self.assertTrue(glyf["uni4E01"].isComposite())
                self.assertEqual(hmtx["uni4E01"], (1000, 50))
                self.assertEqual(
                    glyph_coordinates(font, "uni4E01"),
                    [(50, 120), (1050, 120), (1050, 820), (50, 820)],
                )
                self.assertTrue(glyf["uni4E02"].isComposite())
                self.assertEqual(hmtx["uni4E02"], (1000, 75))
                self.assertEqual(
                    glyph_coordinates(font, "uni4E02"),
                    [(75, 130), (1075, 130), (1075, 830), (75, 830)],
                )
                # Composite with zero-width mark stays composite and centers the mark.
                self.assertTrue(glyf["uni4E03"].isComposite())
                self.assertEqual(hmtx["uni4E03"], (1000, 0))
                mark_xs = [x for x, y in glyph_coordinates(font, "uni4E03") if y == 850]
                self.assertEqual((min(mark_xs), max(mark_xs)), (400, 600))
                self.assertEqual(hmtx["markZero"], (0, 500))
                # Different-target composite (900 -> 1000) is decomposed and shifted by -150.
                self.assertFalse(glyf["uniAC01"].isComposite())
                self.assertEqual(hmtx["uniAC01"], (900, 0))
                self.assertEqual(
                    glyph_coordinates(font, "uniAC01"),
                    [(0, 100), (1000, 100), (1000, 800), (0, 800)],
                )
                # Later rule (850) overrides earlier rule (900) on shared glyph uniAC00;
                # uniAC02 (900 -> uniAC00 850) decomposes cleanly.
                self.assertEqual(hmtx["uniAC00"][0], 850)
                self.assertFalse(glyf["uniAC02"].isComposite())
                self.assertEqual(hmtx["uniAC02"], (900, 30))
                # Separate punctuation scale (0.8) & special quoteleft.full update LSB.
                self.assertEqual(hmtx["uni3001"], (1000, 100))
                self.assertEqual(
                    hmtx["quoteleft.full"], (1000, glyf["quoteleft.full"].xMin)
                )
            finally:
                font.close()

    def test_composite_non_identity_matrices_point_attach_and_zero_width_scale(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            glyphs: dict[str, Any] = {
                ".notdef": self._rect_glyph(50, 0, 550, 700),
                "base": self._rect_glyph(200, 0, 1000, 800),
                "anchorTarget": self._rect_glyph(300, 100, 700, 500),
            }
            p_id = TTGlyphPen(glyphs)
            p_id.addComponent("base", (1, 0, 0, 1, 20, 10))
            glyphs["compIdentity"] = p_id.glyph()

            p_scale = TTGlyphPen(glyphs)
            p_scale.addComponent("base", (0.5, 0, 0, 0.5, 0, 0))
            glyphs["compScaled"] = p_scale.glyph()

            p_mirror = TTGlyphPen(glyphs)
            p_mirror.addComponent("base", (-1, 0, 0, 1, 1200, 0))
            glyphs["compMirrored"] = p_mirror.glyph()

            p_rot = TTGlyphPen(glyphs)
            p_rot.addComponent("base", (0, -1, 1, 0, 1000, 1000))
            glyphs["compRotated"] = p_rot.glyph()

            pt_comp = Glyph()
            pt_comp.numberOfContours = -1
            c1, c2 = GlyphComponent(), GlyphComponent()
            c1.glyphName, c1.x, c1.y, c1.flags = "base", 0, 0, 0
            c2.glyphName, c2.firstPt, c2.secondPt, c2.flags = "anchorTarget", 0, 0, 0
            pt_comp.components = [c1, c2]
            glyphs["compPointAttach"] = pt_comp

            p_zw = TTGlyphPen(glyphs)
            p_zw.addComponent("base", (1, 0, 0, 1, 0, 0))
            glyphs["zwComp"] = p_zw.glyph()

            metrics = {
                ".notdef": (600, 50),
                "base": (1200, 200),
                "anchorTarget": (1200, 300),
                "compIdentity": (1200, 220),
                "compScaled": (1200, 100),
                "compMirrored": (1200, 200),
                "compRotated": (1200, 1000),
                "compPointAttach": (1200, 200),
                "zwComp": (0, 200),
            }
            cmap = {
                0xAC00: "base",
                0xAC01: "compIdentity",
                0xAC02: "compScaled",
                0xAC03: "compMirrored",
                0xAC04: "compRotated",
                0xAC05: "compPointAttach",
                0x0301: "zwComp",
            }
            font = self._make_synthetic_ttf(root / "matrix.ttf", glyphs, metrics, cmap)
            try:
                orig_pt = glyph_coordinates(font, "compPointAttach")
                orig_rot = glyph_coordinates(font, "compRotated")
                change_glyph_width_or_scale(
                    font, match_width=1200, target_width=900, scale_factor=(1.0, 1.0)
                )
                font = roundtrip_font(font, root / "matrix-out.ttf")
                self.assertTrue(font["glyf"]["compIdentity"].isComposite())
                self.assertEqual(font["hmtx"]["compIdentity"], (900, 70))
                self.assertFalse(font["glyf"]["compScaled"].isComposite())
                self.assertEqual(font["hmtx"]["compScaled"], (900, -50))
                self.assertFalse(font["glyf"]["compMirrored"].isComposite())
                self.assertEqual(font["hmtx"]["compMirrored"], (900, 50))
                self.assertFalse(font["glyf"]["compRotated"].isComposite())
                self.assertEqual(
                    glyph_coordinates(font, "compRotated"),
                    [(x - 150, y) for x, y in orig_rot],
                )
                self.assertFalse(font["glyf"]["compPointAttach"].isComposite())
                self.assertEqual(
                    glyph_coordinates(font, "compPointAttach"),
                    [(x - 150, y) for x, y in orig_pt],
                )
                # Zero-width composite referencing shifted base must not inherit -150.
                self.assertFalse(font["glyf"]["zwComp"].isComposite())
                self.assertEqual(font["hmtx"]["zwComp"], (0, 200))
            finally:
                font.close()

            # Zero-width composite with target_width == match_width (1200) and scale_x = 0.8:
            # base shifts by +120, but zwComp must only scale [200..1000] -> [160..800].
            font_zw = self._make_synthetic_ttf(
                root / "zw-scale.ttf", glyphs, metrics, cmap
            )
            try:
                change_glyph_width_or_scale(
                    font_zw,
                    match_width=1200,
                    target_width=1200,
                    scale_factor=(0.8, 1.0),
                )
                font_zw = roundtrip_font(font_zw, root / "zw-scale-out.ttf")
                self.assertFalse(font_zw["glyf"]["zwComp"].isComposite())
                zw_xs = [x for x, _ in glyph_coordinates(font_zw, "zwComp")]
                self.assertEqual((min(zw_xs), max(zw_xs)), (160, 800))
                self.assertEqual(font_zw["hmtx"]["zwComp"], (0, 160))
            finally:
                font_zw.close()

    def test_multilevel_composite_bounds_independent_of_glyph_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orders = (
                [".notdef", "outer", "mid", "leaf", "uni4E00"],
                [".notdef", "leaf", "mid", "outer", "uni4E00"],
            )
            results: list[tuple[int, int, int, int]] = []
            for idx, order in enumerate(orders):
                glyphs: dict[str, Any] = {
                    ".notdef": self._rect_glyph(50, 0, 550, 700),
                    "leaf": self._rect_glyph(100, 0, 500, 700),
                    "uni4E00": self._rect_glyph(100, 100, 1100, 800),
                }
                p_mid = TTGlyphPen(glyphs)
                p_mid.addComponent("leaf", (1, 0, 0, 1, 20, 0))
                glyphs["mid"] = p_mid.glyph()
                p_out = TTGlyphPen(glyphs)
                p_out.addComponent("mid", (1, 0, 0, 1, 30, 0))
                glyphs["outer"] = p_out.glyph()
                font = self._make_synthetic_ttf(
                    root / f"nested-{idx}.ttf",
                    glyphs=glyphs,
                    metrics={
                        ".notdef": (600, 50),
                        "leaf": (600, 100),
                        "mid": (1000, 120),
                        "outer": (1000, 150),
                        "uni4E00": (1200, 100),
                    },
                    cmap={0x0041: "leaf", 0x4E00: "uni4E00"},
                    glyph_order=order,
                )
                try:
                    font_config = ResolvedConfig()
                    font_config.feature.width = "slim"
                    apply_cjk_width_transform(
                        font, font_config, CJKCommonBuildOptions(narrow=True)
                    )
                    font = roundtrip_font(font, root / f"nested-{idx}-out.ttf")
                    leaf_xmin = font["glyf"]["leaf"].xMin
                    self.assertEqual(font["hmtx"]["mid"][1], leaf_xmin + 20)
                    self.assertEqual(font["hmtx"]["outer"][1], leaf_xmin + 50)
                    results.append(
                        (
                            font["glyf"]["outer"].xMin,
                            font["glyf"]["outer"].xMax,
                            font["hmtx"]["outer"][1],
                            font["hmtx"]["leaf"][0],
                        )
                    )
                finally:
                    font.close()
            self.assertEqual(results[0], results[1])

    def test_verify_cjk_widths_strict_custom_zero_width_and_nf_propo(self) -> None:
        rules = (CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = ResolvedConfig()

            # Out-of-range custom width (> 2 * glyph_width) rejected before transform.
            font = self._build_width_and_composite_font(root / "strict.ttf")
            try:
                with self.assertRaisesRegex(ValueError, "1200"):
                    resolve_narrowed_glyph_widths(
                        font,
                        font_config,
                        CJKCommonBuildOptions(narrow=True),
                        (
                            CJKNarrowedGlyphWidthRule(
                                width=1201, ranges=((0xAC00, 0xAC00),)
                            ),
                        ),
                    )
                expected = self._run_cjk_width_pipeline(
                    font, font_config, CJKCommonBuildOptions(narrow=True), rules
                )
                # Matched glyph corrupted to 600 / 0 / 1000, or unmatched corrupted to 900.
                for glyph_name, bad_width in (
                    ("uniAC00", 600),
                    ("uniAC00", 0),
                    ("uniAC00", 1000),
                    ("uni4E00", 900),
                ):
                    with self.subTest(glyph=glyph_name, bad_width=bad_width):
                        orig = font["hmtx"][glyph_name]
                        font["hmtx"][glyph_name] = (bad_width, 0)
                        try:
                            with self.assertRaisesRegex(Exception, glyph_name):
                                verify_cjk_widths(
                                    font,
                                    font_config,
                                    "strict",
                                    False,
                                    True,
                                    expected_custom_widths=expected,
                                )
                        finally:
                            font["hmtx"][glyph_name] = orig
            finally:
                font.close()

            # Zero-width glyph in custom range stays 0; Nerd Font Propo still checks custom widths.
            propo_config = ResolvedConfig()
            propo_config.nerd_font.propo = True
            propo_font = self._make_synthetic_ttf(
                root / "propo.ttf",
                glyphs={
                    ".notdef": self._rect_glyph(50, 0, 550, 700),
                    "nfIcon": self._rect_glyph(0, 0, 777, 700),
                    "uniAC00": self._rect_glyph(150, 100, 1050, 800),
                    "zwHangul": self._rect_glyph(400, 750, 600, 850),
                },
                metrics={
                    ".notdef": (600, 50),
                    "nfIcon": (777, 0),
                    "uniAC00": (1200, 150),
                    "zwHangul": (0, 400),
                },
                cmap={0xE000: "nfIcon", 0xAC00: "uniAC00", 0xAC10: "zwHangul"},
            )
            try:
                expected = self._run_cjk_width_pipeline(
                    propo_font, propo_config, CJKCommonBuildOptions(narrow=True), rules
                )
                self.assertEqual(propo_font["hmtx"]["zwHangul"][0], 0)
                self.assertNotIn("zwHangul", expected)
                propo_font["hmtx"]["uniAC00"] = (1000, 0)
                with self.assertRaisesRegex(Exception, "uniAC00"):
                    verify_cjk_widths(
                        propo_font,
                        propo_config,
                        "propo",
                        True,
                        True,
                        expected_custom_widths=expected,
                    )
            finally:
                propo_font.close()

    def test_gsub_width_propagation_order_independence_and_isolation(self) -> None:
        font_config = ResolvedConfig()
        narrow_opts = CJKCommonBuildOptions(narrow=True)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Unequal-length paths requiring same width (900) must not conflict,
            #    independent of cmap/lookup order; independent mapped glyph B stays unmodified;
            #    half-width and zero-width sources do not propagate into full-width glyphs.
            for idx, (cmap, fea_body) in enumerate(
                (
                    (
                        {
                            0x3001: "A",
                            0x3002: "C",
                            0x3003: "mappedTarget",
                            0x0041: "halfSrc",
                            0x0301: "zwSrc",
                        },
                        "feature cv99 { sub A by B; sub B by X; sub C by D; sub D by E; sub E by X; } cv99; "
                        "feature locl { sub A by mappedTarget; sub halfSrc by halfAlt; sub zwSrc by zwAlt; } locl;",
                    ),
                    (
                        {
                            0x0301: "zwSrc",
                            0x0041: "halfSrc",
                            0x3003: "mappedTarget",
                            0x3002: "C",
                            0x3001: "A",
                        },
                        "feature locl { sub zwSrc by zwAlt; sub halfSrc by halfAlt; sub A by mappedTarget; } locl; "
                        "feature cv99 { sub E by X; sub D by E; sub C by D; sub B by X; sub A by B; } cv99;",
                    ),
                )
            ):
                with self.subTest(order=idx):
                    names = [
                        ".notdef",
                        "A",
                        "B",
                        "C",
                        "D",
                        "E",
                        "X",
                        "mappedTarget",
                        "halfSrc",
                        "halfAlt",
                        "zwSrc",
                        "zwAlt",
                    ]
                    font = self._make_synthetic_ttf(
                        root / f"prop-{idx}.ttf",
                        glyphs={n: self._rect_glyph(100, 0, 300, 200) for n in names},
                        metrics={
                            n: (
                                (600, 100)
                                if n in (".notdef", "halfSrc")
                                else (0, 100)
                                if n == "zwSrc"
                                else (1200, 100)
                            )
                            for n in names
                        },
                        cmap=cmap,
                    )
                    try:
                        addOpenTypeFeaturesFromString(
                            font,
                            f"languagesystem DFLT dflt; {fea_body}",
                        )
                        resolved = resolve_narrowed_glyph_widths(
                            font,
                            font_config,
                            narrow_opts,
                            (
                                CJKNarrowedGlyphWidthRule(
                                    width=900,
                                    ranges=(
                                        (0x3001, 0x3002),
                                        (0x0041, 0x0041),
                                        (0x0301, 0x0301),
                                    ),
                                ),
                            ),
                        )
                        self.assertEqual(
                            resolved,
                            {
                                "A": 900,
                                "B": 900,
                                "C": 900,
                                "D": 900,
                                "E": 900,
                                "X": 900,
                            },
                        )
                        self.assertNotIn("mappedTarget", resolved)
                        self.assertNotIn("halfAlt", resolved)
                        self.assertNotIn("zwAlt", resolved)
                    finally:
                        font.close()

            # 2. Real shared-alternate conflicts (900 vs 800, and 900 vs default 1000).
            for label, rules in (
                (
                    "two-custom",
                    (
                        CJKNarrowedGlyphWidthRule(
                            width=900, ranges=((0x3001, 0x3001),)
                        ),
                        CJKNarrowedGlyphWidthRule(
                            width=800, ranges=((0x3002, 0x3002),)
                        ),
                    ),
                ),
                (
                    "custom-vs-default",
                    (CJKNarrowedGlyphWidthRule(width=900, ranges=((0x3001, 0x3001),)),),
                ),
            ):
                with self.subTest(conflict=label):
                    names = [".notdef", "A", "B", "C", "D", "X"]
                    font = self._make_synthetic_ttf(
                        root / f"conflict-{label}.ttf",
                        glyphs={n: self._rect_glyph(100, 0, 300, 200) for n in names},
                        metrics={
                            n: (600, 100) if n == ".notdef" else (1200, 100)
                            for n in names
                        },
                        cmap={0x3001: "A", 0x3002: "C"},
                    )
                    try:
                        addOpenTypeFeaturesFromString(
                            font,
                            "languagesystem DFLT dflt; feature cv99 { "
                            "sub A by B; sub B by X; sub C by D; sub D by X; } cv99;",
                        )
                        with self.assertRaisesRegex(ValueError, "X"):
                            resolve_narrowed_glyph_widths(
                                font, font_config, narrow_opts, rules
                            )
                    finally:
                        font.close()

    def test_feature_interaction_with_custom_narrowed_widths(self) -> None:
        fea_source = (
            "languagesystem DFLT dflt;\n"
            "languagesystem hani ZHT;\n"
            "lookup PunctTW {\n"
            "  sub uni3001 by uni3001.tw;\n"
            "  sub uni3002 by uni3002.tw;\n"
            "} PunctTW;\n"
            "feature locl { script hani; language ZHT; lookup PunctTW; } locl;\n"
            "feature cpct { lookup PunctTW; } cpct;\n"
            "feature cv99 { lookup PunctTW; } cv99;\n"
        )

        def make_feature_font(path: Path) -> TTFont:
            return self._make_synthetic_ttf(
                path,
                glyphs={
                    ".notdef": self._rect_glyph(50, 0, 550, 700),
                    "A": self._rect_glyph(50, 0, 550, 700),
                    "uni4E00": self._rect_glyph(100, 100, 1100, 800),
                    "uni3001": self._rect_glyph(100, 100, 300, 300),
                    "uni3001.tw": self._rect_glyph(500, 400, 700, 600),
                    "uni3002": self._rect_glyph(100, 100, 300, 300),
                    "uni3002.tw": self._rect_glyph(500, 400, 700, 600),
                },
                metrics={
                    ".notdef": (600, 50),
                    "A": (600, 50),
                    "uni4E00": (1200, 100),
                    "uni3001": (1200, 100),
                    "uni3001.tw": (1200, 500),
                    "uni3002": (1200, 100),
                    "uni3002.tw": (1200, 500),
                },
                cmap={
                    0x0041: "A",
                    0x4E00: "uni4E00",
                    0x3001: "uni3001",
                    0x3002: "uni3002",
                },
            )

        def gsub_single_target(f: TTFont, source_name: str) -> str:
            for lookup in cast("Any", f["GSUB"]).table.LookupList.Lookup:
                if lookup.LookupType == 1:
                    for subtable in lookup.SubTable:
                        if source_name in subtable.mapping:
                            return subtable.mapping[source_name]
            raise AssertionError(f"No GSUB single sub for {source_name}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            features_dir = root / "sources" / "features"
            features_dir.mkdir(parents=True)
            (features_dir / "regular_cn.fea").write_text(fea_source, encoding="utf-8")

            runtime_context = make_runtime_context(root)
            runtime_context.src_dir = str(root / "sources")
            font_config = make_font_config()
            font_config.behavior.apply_fea_file = True

            def make_entry(
                freeze_feature: str | None,
                rules: tuple[CJKNarrowedGlyphWidthRule, ...],
            ) -> ResolvedCJKBuildEntry:
                base_entry = make_custom_entry("TC")
                base_entry.build_config = CJKBuildConfig(
                    source=base_entry.build_config.source,
                    locale_name="TC",
                    language="Latn, Hant",
                    freeze_feature=freeze_feature,
                    narrowed_glyph_width_config=rules,
                )
                base_entry.common_options = CJKCommonBuildOptions(
                    fix_meta_table=True, narrow=True
                )
                return base_entry

            rule_900 = (
                CJKNarrowedGlyphWidthRule(width=900, ranges=((0x3001, 0x3001),)),
            )

            # 1. Frozen cv99 + custom width: uni3001 gets centered .tw outline at 900.
            font_frozen = make_feature_font(root / "frozen.ttf")
            try:
                postprocess_cjk_extended_static_font(
                    font_frozen,
                    make_entry("cv99", rule_900),
                    font_config,
                    runtime_context,
                    "Regular",
                )
                font_frozen = roundtrip_font(font_frozen, root / "frozen-out.ttf")
                self.assertEqual(font_frozen["hmtx"]["uni3001"], (900, 350))
                self.assertEqual(
                    font_frozen["hmtx"][gsub_single_target(font_frozen, "uni3001")],
                    (900, 350),
                )
                self.assertEqual(
                    glyph_coordinates(font_frozen, "uni3001"),
                    [(350, 400), (550, 400), (550, 600), (350, 600)],
                )
                self.assertEqual(font_frozen["hmtx"]["uni3002"], (1000, 400))
                self.assertEqual(font_frozen.table("hhea").advanceWidthMax, 1000)
                self.assertFalse(bool(font_frozen.table("post").isFixedPitch))
                self.assertEqual(font_frozen.table("OS/2").panose.bProportion, 0)
            finally:
                font_frozen.close()

            # 2. Unfrozen cv99/locl/cpct: alternate still inherits width 900.
            font_unfrozen = make_feature_font(root / "unfrozen.ttf")
            try:
                postprocess_cjk_extended_static_font(
                    font_unfrozen,
                    make_entry(None, rule_900),
                    font_config,
                    runtime_context,
                    "Regular",
                )
                font_unfrozen = roundtrip_font(font_unfrozen, root / "unfrozen-out.ttf")
                self.assertEqual(font_unfrozen["hmtx"]["uni3001"], (900, -50))
                self.assertEqual(
                    font_unfrozen["hmtx"][gsub_single_target(font_unfrozen, "uni3001")],
                    (900, 350),
                )
            finally:
                font_unfrozen.close()

            # 3. Frozen substitution targeting a mapped glyph with a different width
            #    must fail verification rather than weakening expected_custom_widths.
            (features_dir / "regular_cn.fea").write_text(
                "languagesystem DFLT dflt;\nfeature cv99 { sub uni3001 by uni3002; } cv99;\n",
                encoding="utf-8",
            )
            font_bad_freeze = make_feature_font(root / "bad-freeze.ttf")
            try:
                with self.assertRaisesRegex(Exception, "uni3001"):
                    postprocess_cjk_extended_static_font(
                        font_bad_freeze,
                        make_entry("cv99", rule_900),
                        font_config,
                        runtime_context,
                        "Regular",
                    )
            finally:
                font_bad_freeze.close()

    def test_static_and_variable_cjk_language_metadata_consistency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            font_config.behavior.apply_fea_file = True
            runtime_context = make_runtime_context(root)
            features_dir = root / "sources" / "features"
            features_dir.mkdir(parents=True)
            (features_dir / "regular_cn.fea").write_text("", encoding="utf-8")
            runtime_context.src_dir = str(root / "sources")

            builtin_kr = ResolvedCJKBuildEntry(
                entry_id="kr",
                locale_name="KR",
                build_config=build_preset_config("kr"),
                common_options=CJKCommonBuildOptions(fix_meta_table=True),
                is_builtin=True,
                preset_id="kr",
                preset_spec=get_preset("kr"),
            )
            override_kr = ResolvedCJKBuildEntry(
                entry_id="kr",
                locale_name="KR",
                build_config=build_preset_config("kr"),
                common_options=CJKCommonBuildOptions(
                    fix_meta_table=True, language="Latn, Kore"
                ),
                is_builtin=True,
                preset_id="kr",
                preset_spec=get_preset("kr"),
            )
            disabled_kr = ResolvedCJKBuildEntry(
                entry_id="kr",
                locale_name="KR",
                build_config=build_preset_config("kr"),
                common_options=CJKCommonBuildOptions(fix_meta_table=False),
                is_builtin=True,
                preset_id="kr",
                preset_spec=get_preset("kr"),
            )

            for label, entry, expected_meta, expected_cp in (
                (
                    "builtin",
                    builtin_kr,
                    {"dlng": "Latn, Hang", "slng": "Latn, Hang"},
                    get_preset("kr").code_page_range1,
                ),
                (
                    "override",
                    override_kr,
                    {"dlng": "Latn, Kore", "slng": "Latn, Kore"},
                    get_preset("kr").code_page_range1,
                ),
                ("disabled", disabled_kr, None, None),
            ):
                with self.subTest(case=label):
                    static_font = _build_ribbi_test_font(root / f"static-{label}.ttf")
                    var_font = build_test_font(root / f"var-{label}.ttf", variable=True)
                    try:
                        orig_var_cp = var_font.table("OS/2").ulCodePageRange1

                        postprocess_cjk_extended_static_font(
                            static_font, entry, font_config, runtime_context, "Regular"
                        )
                        _update_cjk_variable_names(
                            var_font, entry, font_config, "KR", is_italic=False
                        )

                        if expected_meta is None:
                            self.assertNotIn("meta", static_font)
                            self.assertNotIn("meta", var_font)
                            self.assertEqual(
                                static_font.table("OS/2").ulCodePageRange1 & (1 << 19),
                                0,
                            )
                            self.assertEqual(
                                var_font.table("OS/2").ulCodePageRange1, orig_var_cp
                            )
                        else:
                            self.assertEqual(
                                cast("MetaTable", static_font["meta"]).data,
                                expected_meta,
                            )
                            self.assertEqual(
                                cast("MetaTable", var_font["meta"]).data, expected_meta
                            )
                            self.assertEqual(
                                static_font.table("OS/2").ulCodePageRange1, expected_cp
                            )
                            self.assertEqual(
                                var_font.table("OS/2").ulCodePageRange1, expected_cp
                            )
                    finally:
                        static_font.close()
                        var_font.close()

    def test_is_ribbi_bold_only_matches_bold_and_bold_italic(self) -> None:
        for style, expected in (
            ("Regular", False),
            ("Bold", True),
            ("Italic", False),
            ("BoldItalic", True),
            ("Bold Italic", True),
            ("Thin", False),
            ("ExtraLight", False),
            ("Light", False),
            ("Medium", False),
            ("SemiBold", False),
            ("SemiBoldItalic", False),
            ("ExtraBold", False),
            ("ExtraBoldItalic", False),
        ):
            with self.subTest(style=style):
                self.assertEqual(is_ribbi_bold(style), expected)

    def test_sync_ribbi_style_metadata_matrix_and_stale_correction(self) -> None:
        matrix = (
            ("Regular", False, False, 400, 0xC0, 0xC0, 0x00),
            ("Bold", True, False, 700, 0xC0, 0xA0, 0x01),
            ("Italic", False, True, 400, 0xC0, 0x81, 0x02),
            ("BoldItalic", True, True, 700, 0x81, 0xA1, 0x03),
            ("SemiBold", False, False, 600, 0xC0, 0xC0, 0x00),
            ("SemiBoldItalic", False, True, 600, 0xC0, 0x81, 0x02),
            ("ExtraBold", False, False, 800, 0xC0, 0xC0, 0x00),
            ("ExtraBoldItalic", False, True, 800, 0xC0, 0x81, 0x02),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for (
                style,
                is_bold,
                is_italic,
                weight_class,
                initial_fs,
                expected_fs,
                expected_mac,
            ) in matrix:
                with self.subTest(style=style):
                    font = _build_ribbi_test_font(
                        root / f"{style}.ttf",
                        italic_angle_deg=10.0 if is_italic else 0.0,
                        fs_selection=initial_fs | (1 << OBLIQUE_BIT),
                        mac_style=0x00,
                        weight_class=weight_class,
                    )
                    try:
                        sync_ribbi_style_metadata(
                            font, is_bold=is_bold, is_italic=is_italic
                        )
                        self.assertEqual(font.table("OS/2").fsSelection, expected_fs)
                        self.assertEqual(font.table("head").macStyle, expected_mac)
                        self.assertTrue(
                            font.table("OS/2").fsSelection & (1 << USE_TYPO_METRICS_BIT)
                        )
                    finally:
                        font.close()

    def test_fix_italic_metadata_sets_ribbi_bold_bits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for style, slant, is_bold, weight, exp_fs, exp_mac in (
                ("Regular", 0.0, False, 400, 0xC0, 0x00),
                ("Bold", 0.0, True, 700, 0xA0, 0x01),
                ("Italic", 10.0, False, 400, 0x81, 0x02),
                ("BoldItalic", 10.0, True, 700, 0xA1, 0x03),
            ):
                with self.subTest(style=style):
                    font = _build_ribbi_test_font(
                        root / f"Fix-{style}.ttf",
                        italic_angle_deg=slant,
                        fs_selection=0xC0,
                        mac_style=0x00,
                        weight_class=weight,
                    )
                    try:
                        fix_italic_metadata(font, is_bold=is_bold)
                        self.assertEqual(font.table("OS/2").fsSelection, exp_fs)
                        self.assertEqual(font.table("head").macStyle, exp_mac)
                    finally:
                        font.close()

    def test_update_italic_metadata_supports_bold_and_preserves_existing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bold_font = _build_ribbi_test_font(
                root / "Bold.ttf", fs_selection=0xA0, mac_style=0x01
            )
            stale_font = _build_ribbi_test_font(
                root / "Stale.ttf", fs_selection=0xC0, mac_style=0x00
            )
            try:
                update_italic_metadata(bold_font, 10.0)
                self.assertEqual(bold_font.table("OS/2").fsSelection, 0xA1)
                self.assertEqual(bold_font.table("head").macStyle, 0x03)

                update_italic_metadata(stale_font, 10.0, is_bold=True)
                self.assertEqual(stale_font.table("OS/2").fsSelection, 0xA1)
                self.assertEqual(stale_font.table("head").macStyle, 0x03)
            finally:
                bold_font.close()
                stale_font.close()

    def test_cjk_static_and_base_postprocess_fix_ribbi_bits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            font_config.behavior.apply_fea_file = True
            runtime_context = make_runtime_context(root)
            features_dir = root / "sources" / "features"
            features_dir.mkdir(parents=True)
            (features_dir / "regular_cn.fea").write_text("", encoding="utf-8")
            (features_dir / "italic_cn.fea").write_text("", encoding="utf-8")
            runtime_context.src_dir = str(root / "sources")
            entry = make_custom_entry("CN")
            cjk_config = CJKBuildConfig(
                source=CJKSourceConfig(
                    path=root / "source.ttf",
                    masters={
                        100: {"wght": 100},
                        400: {"wght": 400},
                        800: {"wght": 800},
                    },
                ),
                locale_name="CN",
            )

            cases = (
                ("Regular", False, 0xC0, 0x00, 400),
                ("Bold", False, 0xA0, 0x01, 700),
                ("Italic", True, 0x81, 0x02, 400),
                ("Bold", True, 0xA1, 0x03, 700),
                ("SemiBold", False, 0xC0, 0x00, 600),
                ("SemiBold", True, 0x81, 0x02, 600),
            )
            for name, is_italic, expected_fs, expected_mac, weight in cases:
                style_compact = (f"{name}Italic" if is_italic else name).replace(
                    "RegularItalic", "Italic"
                )
                with self.subTest(style=style_compact):
                    initial_fs = 0x81 if is_italic else 0xC0
                    initial_mac = 0x02 if is_italic else 0x00

                    ext_font = _build_ribbi_test_font(
                        root / f"ext-{style_compact}.ttf",
                        italic_angle_deg=10.0 if is_italic else 0.0,
                        fs_selection=initial_fs,
                        mac_style=initial_mac,
                        weight_class=weight,
                    )
                    try:
                        postprocess_cjk_extended_static_font(
                            ext_font,
                            entry,
                            font_config,
                            runtime_context,
                            style_compact,
                        )
                        self.assertEqual(
                            ext_font.table("OS/2").fsSelection, expected_fs
                        )
                        self.assertEqual(ext_font.table("head").macStyle, expected_mac)
                    finally:
                        ext_font.close()

                    base_font = _build_ribbi_test_font(
                        root / f"base-{style_compact}.ttf",
                        italic_angle_deg=10.0 if is_italic else 0.0,
                        fs_selection=initial_fs,
                        mac_style=initial_mac,
                        weight_class=weight,
                    )
                    out_path = root / f"out-{style_compact}.ttf"
                    try:
                        finalize_static_font_instance(
                            base_font,
                            str(out_path),
                            name,
                            is_italic,
                            cjk_config,
                            font_config,
                        )
                    finally:
                        base_font.close()
                    saved = load_font(out_path)
                    try:
                        self.assertEqual(saved.table("OS/2").fsSelection, expected_fs)
                        self.assertEqual(saved.table("head").macStyle, expected_mac)
                    finally:
                        saved.close()

    def test_build_nf_syncs_ribbi_bits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            runtime_context = make_runtime_context(root)
            for style, expected_fs, expected_mac, weight in (
                ("Regular", 0xC0, 0x00, 400),
                ("Bold", 0xA0, 0x01, 700),
                ("Italic", 0x81, 0x02, 400),
                ("BoldItalic", 0xA1, 0x03, 700),
            ):
                with self.subTest(style=style):
                    src = root / f"MapleMono-{style}.ttf"
                    out = root / "nf" / f"MapleMono-NF-{style}.ttf"
                    stale_font = _build_ribbi_test_font(
                        src,
                        italic_angle_deg=10.0 if "Italic" in style else 0.0,
                        fs_selection=0x81 if "Italic" in style else 0xC0,
                        mac_style=0x02 if "Italic" in style else 0x00,
                        weight_class=weight,
                    )
                    build_nf(
                        src,
                        out,
                        lambda _p, _c, _r, font=stale_font: font,
                        use_font_patcher=False,
                        font_config=font_config,
                        runtime_context=runtime_context,
                    )
                    reopened = load_font(out)
                    try:
                        self.assertEqual(
                            reopened.table("OS/2").fsSelection, expected_fs
                        )
                        self.assertEqual(reopened.table("head").macStyle, expected_mac)
                    finally:
                        reopened.close()

    def test_googlefonts_variable_normalization_updates_tables_and_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_path = root / "MapleMono-Italic[wght].ttf"
            font = build_test_font(font_path)
            from fontTools.fontBuilder import FontBuilder
            from fontTools.otlLib.builder import buildStatTable
            from fontTools.pens.ttGlyphPen import TTGlyphPen
            from fontTools.ttLib.tables._f_v_a_r import NamedInstance

            fb = FontBuilder(1000, isTTF=True)
            fb.setupGlyphOrder([".notdef"])
            fb.setupCharacterMap({})
            fb.setupGlyf({".notdef": TTGlyphPen(None).glyph()})
            fb.setupHorizontalMetrics({".notdef": (600, 0)})
            fb.setupHorizontalHeader(ascent=1020, descent=-300)
            fb.setupNameTable(
                {
                    "familyName": "Maple Mono",
                    "styleName": "Italic",
                    "uniqueFontIdentifier": "Maple Mono Italic",
                    "fullName": "Maple Mono Italic",
                    "psName": "MapleMono-Italic",
                    "typographicFamily": "Maple Mono",
                    "typographicSubfamily": "Italic",
                }
            )
            fb.setupOS2()
            fb.setupPost()
            fb.setupFvar([("wght", 100.0, 400.0, 800.0, "Weight")], [])
            for name_id, style_label, weight_val, ps_id, ps_name in (
                (260, "ThinItalic", 100.0, 261, "MapleMono-ThinItalic"),
                (262, "Italic", 400.0, 263, "MapleMono-Italic"),
                (264, "BoldItalic", 700.0, 265, "MapleMono-BoldItalic"),
            ):
                fb.font["name"].setName(style_label, name_id, 3, 1, 0x409)
                fb.font["name"].setName(ps_name, ps_id, 3, 1, 0x409)
                inst = NamedInstance()
                inst.subfamilyNameID = name_id
                inst.postscriptNameID = ps_id
                inst.coordinates = {"wght": weight_val}
                fb.font["fvar"].instances.append(inst)
            buildStatTable(fb.font, [{"tag": "wght", "name": "Weight"}])
            fb.save(font_path)
            font.close()

            loaded = load_font(font_path)
            try:
                loaded["name"].setName("MapleMono-Italic", 25, 3, 1, 0x409)
                add_weight_axis_values_to_stat(loaded, italic=True)
                add_ital_axis_to_stat(loaded)
                sync_head_font_revision(loaded, "8.004")
                normalize_googlefonts_stat(loaded, italic=True)
                normalize_googlefonts_variable_names(loaded, italic=True)
                set_meta_table(loaded, "Latn", "Latn, Cyrl, Grek")
                apply_unhinted_dropout_control(loaded)

                self.assertAlmostEqual(
                    loaded.table("head").fontRevision, 8.004, places=3
                )
                self.assertEqual(
                    loaded["name"].getDebugName(25),
                    "MapleMonoItalic",
                )
                self.assertIsNone(loaded["name"].getName(16, 3, 1, 0x409))
                self.assertIsNone(loaded["name"].getName(17, 3, 1, 0x409))
                instance_names = [
                    loaded["name"].getDebugName(inst.subfamilyNameID)
                    for inst in loaded["fvar"].instances
                ]
                self.assertEqual(
                    instance_names, ["Thin Italic", "Italic", "Bold Italic"]
                )
                self.assertIn("prep", loaded)
                self.assertIn("gasp", loaded)
                self.assertEqual(
                    cast("MetaTable", loaded["meta"]).data,
                    {"dlng": "Latn", "slng": "Latn, Cyrl, Grek"},
                )
            finally:
                loaded.close()

    def test_run_googlefonts_qa_targets_expected_variable_fonts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            runtime_context = make_runtime_context(root)
            var_dir = Path(runtime_context.output_variable)
            var_dir.mkdir(parents=True)
            reg_path = var_dir / f"{font_config.family_name_compact}[wght].ttf"
            ita_path = var_dir / f"{font_config.family_name_compact}-Italic[wght].ttf"
            build_test_font(reg_path).close()
            build_test_font(ita_path).close()

            with patch("fontbakery.cli.main", return_value=0) as mock_fb:
                report_path = run_googlefonts_qa(font_config, runtime_context)

            mock_fb.assert_called_once_with()
            self.assertEqual(
                report_path,
                Path(runtime_context.output_dir) / "report.md",
            )

    def test_run_googlefonts_qa_requires_existing_variable_fonts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            runtime_context = make_runtime_context(root)
            with self.assertRaises(FileNotFoundError):
                run_googlefonts_qa(font_config, runtime_context)

    def test_cjk_geometry_transform_clears_stale_hints_and_preserves_unchanged_glyphs(
        self,
    ) -> None:

        import freetype
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.ttLib.tables.ttProgram import Program

        from scripts.font_ops.fonttools import load_font, newTable
        from scripts.font_ops.glyph_transform import change_glyph_width_or_scale

        def make_rect(x0: int, y0: int, x1: int, y1: int):
            pen = TTGlyphPen(None)
            pen.moveTo((x0, y0))
            pen.lineTo((x0, y1))
            pen.lineTo((x1, y1))
            pen.lineTo((x1, y0))
            pen.closePath()
            return pen.glyph()

        with tempfile.TemporaryDirectory() as tmp:
            font_path = Path(tmp) / "hinted_transform.ttf"
            builder = FontBuilder(1000, isTTF=True)
            glyphs = {
                ".notdef": TTGlyphPen(None).glyph(),
                "A": make_rect(60, 0, 540, 700),
                "mark": make_rect(-200, 720, -100, 800),
                "full": make_rect(100, 100, 1100, 600),
            }
            comp_pen = TTGlyphPen(glyphs)
            comp_pen.addComponent("A", (1, 0, 0, 1, 0, 0))
            comp_pen.addComponent("mark", (1, 0, 0, 1, 500, 0))
            glyphs["Aacute"] = comp_pen.glyph()

            builder.setupGlyphOrder(list(glyphs))
            builder.setupCharacterMap(
                {0x0041: "A", 0x0301: "mark", 0x3001: "full", 0x00C1: "Aacute"}
            )
            builder.setupGlyf(glyphs)
            builder.setupHorizontalMetrics(
                {
                    ".notdef": (600, 0),
                    "A": (600, 60),
                    "mark": (0, -200),
                    "full": (1200, 100),
                    "Aacute": (600, 60),
                }
            )
            builder.setupHorizontalHeader(ascent=900, descent=-200)
            builder.setupNameTable(
                {"familyName": "HintTransform", "styleName": "Regular"}
            )
            builder.setupOS2(
                sTypoAscender=900,
                sTypoDescender=-200,
                usWinAscent=900,
                usWinDescent=200,
            )
            builder.setupPost()
            builder.setupMaxp()
            font = builder.font

            from array import array

            cvt: Any = newTable("cvt ")
            cvt.values = array("h", [800])
            font["cvt "] = cvt
            for tag, asm in (("fpgm", []), ("prep", ["SVTCA[0]", "RTG[]"])):
                tbl: Any = newTable(tag)
                prog = Program()
                prog.fromAssembly(asm)
                tbl.program = prog
                font[tag] = tbl

            # Bytecode that snaps point 0's Y to CVT[0] (800 FUnits).
            cvt_prog = Program()
            cvt_prog.fromAssembly(["SVTCA[0]", "PUSHB[]", "0", "0", "MIAP[0]"])
            nop_prog = Program()
            nop_prog.fromAssembly(["SVTCA[0]"])
            glyf = font["glyf"]
            glyf["A"].program = nop_prog
            glyf["mark"].program = cvt_prog
            glyf["full"].program = cvt_prog
            glyf["Aacute"].program = nop_prog
            maxp: Any = font["maxp"]
            maxp.maxStackElements = 4
            maxp.maxSizeOfInstructions = max(
                len(cvt_prog.getBytecode()), len(nop_prog.getBytecode())
            )
            font.save(font_path)

            with load_font(font_path) as loaded:
                change_glyph_width_or_scale(
                    font=loaded,
                    match_width=1200,
                    target_width=1000,
                    scale_factor=(0.8, 0.8),
                )
                loaded.save(font_path)

            with load_font(font_path) as out:
                out_glyf = out.table("glyf")
                self.assertTrue(out_glyf["A"].program.getBytecode())
                self.assertFalse(out_glyf["full"].program.getBytecode())
                self.assertFalse(out_glyf["mark"].program.getBytecode())
                self.assertFalse(out_glyf["Aacute"].program.getBytecode())

            face = freetype.Face(str(font_path))
            face.set_pixel_sizes(16, 16)
            flags = (
                freetype.FT_LOAD_FLAGS["FT_LOAD_DEFAULT"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_NO_BITMAP"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_NO_AUTOHINT"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_PEDANTIC"]
            )
            for cp in (0x0041, 0x0301, 0x3001, 0x00C1):
                face.load_char(chr(cp), flags)
            face.load_char(chr(0x3001), flags)
            full_y0 = face.glyph.outline.points[0][1]
            # Scaled y0 is 80 FUnits (~82 in 26.6 at 16ppem), far below stale CVT[0]=800 (~819).
            self.assertLess(full_y0, 200)


if __name__ == "__main__":
    unittest.main()
