from __future__ import annotations

import math
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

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
    verify_cjk_widths,
)
from scripts.cjk.variable import update_italic_metadata
from scripts.config.base import (
    CJKCommonBuildOptions,
    ResolvedCJKBuildEntry,
    ResolvedConfig,
)
from scripts.font_ops.fonttools import MetaTable, TTFont, load_font
from scripts.font_ops.metadata import (
    OBLIQUE_BIT,
    fix_italic_metadata,
    set_meta_table,
    sync_ribbi_style_metadata,
)
from scripts.font_ops.names import is_ribbi_bold
from scripts.pipeline.cjk_outputs import _update_cjk_variable_names
from scripts.pipeline.nerd_fonts import build_nf
from scripts.task import googlefonts
from scripts.task.googlefonts import (
    DESIGN_LANGUAGES,
    SUPPORTED_LANGUAGES,
    apply_googlefonts_meta,
)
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

    def test_apply_cjk_width_transform_applies_per_range_narrowed_widths(self) -> None:
        def build_cjk_width_font(path: Path) -> TTFont:
            glyph_order = [".notdef", "A", "uni4E00", "uniAC00"]
            builder = FontBuilder(1000, isTTF=True)
            builder.setupGlyphOrder(glyph_order)
            builder.setupCharacterMap({0x41: "A", 0x4E00: "uni4E00", 0xAC00: "uniAC00"})

            def rect_glyph(x0: int, x1: int):
                pen = TTGlyphPen(None)
                pen.moveTo((x0, 0))
                pen.lineTo((x1, 0))
                pen.lineTo((x1, 700))
                pen.lineTo((x0, 700))
                pen.closePath()
                return pen.glyph()

            builder.setupGlyf(
                {
                    ".notdef": rect_glyph(50, 550),
                    "A": rect_glyph(50, 550),
                    "uni4E00": rect_glyph(100, 1100),
                    "uniAC00": rect_glyph(150, 1050),
                }
            )
            builder.setupHorizontalMetrics(
                {
                    ".notdef": (600, 50),
                    "A": (600, 50),
                    "uni4E00": (1200, 100),
                    "uniAC00": (1200, 150),
                }
            )
            builder.setupHorizontalHeader(ascent=900, descent=-200)
            builder.setupNameTable({"familyName": "Maple Test", "styleName": "Regular"})
            builder.setupOS2()
            builder.setupPost()
            builder.save(path)
            return load_font(path)

        rules = (CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),)
        font_config = ResolvedConfig()

        with tempfile.TemporaryDirectory() as tmp:
            narrow_font = build_cjk_width_font(Path(tmp) / "Narrow.ttf")
            try:
                apply_cjk_width_transform(
                    narrow_font,
                    font_config,
                    CJKCommonBuildOptions(narrow=True),
                    rules,
                )
                hmtx = narrow_font["hmtx"]
                self.assertEqual(hmtx["A"][0], 600)
                self.assertEqual(hmtx["uni4E00"][0], 1000)
                self.assertEqual(hmtx["uniAC00"][0], 900)
                self.assertEqual(narrow_font.table("hhea").advanceWidthMax, 1000)
            finally:
                narrow_font.close()

            wide_font = build_cjk_width_font(Path(tmp) / "Wide.ttf")
            try:
                apply_cjk_width_transform(
                    wide_font,
                    font_config,
                    CJKCommonBuildOptions(narrow=False),
                    rules,
                )
                hmtx = wide_font["hmtx"]
                self.assertEqual(hmtx["uni4E00"][0], 1200)
                self.assertEqual(hmtx["uniAC00"][0], 1200)
            finally:
                wide_font.close()

    def _build_width_and_composite_font(self, path: Path) -> TTFont:
        def rect_glyph(x0: int, y0: int, x1: int, y1: int):
            pen = TTGlyphPen(None)
            pen.moveTo((x0, y0))
            pen.lineTo((x1, y0))
            pen.lineTo((x1, y1))
            pen.lineTo((x0, y1))
            pen.closePath()
            return pen.glyph()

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

        builder = FontBuilder(1000, isTTF=True)
        builder.setupGlyphOrder(glyph_order)
        builder.setupCharacterMap(
            {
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
            }
        )
        builder.setupGlyf(glyphs)
        builder.setupHorizontalMetrics(
            {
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
            }
        )
        builder.setupHorizontalHeader(ascent=900, descent=-200)
        builder.setupNameTable({"familyName": "Maple Test", "styleName": "Regular"})
        builder.setupOS2()
        builder.setupPost(isFixedPitch=True)
        os2 = cast("Any", builder.font["OS/2"])
        os2.panose.bProportion = 9
        builder.font.recalcTimestamp = False
        builder.save(path)
        return load_font(path)

    def test_width_modes_with_cjk_narrow_and_monospace_metadata(self) -> None:
        kr_rules = (CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),)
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
                with self.subTest(
                    width=width_mode, cjk_narrow=cjk_narrow, has_rules=bool(rules)
                ):
                    font_config = ResolvedConfig()
                    font_config.feature.width = width_mode
                    font = self._build_width_and_composite_font(
                        root / f"case-{idx}.ttf"
                    )
                    try:
                        skip_verify = apply_cjk_width_transform(
                            font,
                            font_config,
                            CJKCommonBuildOptions(narrow=cjk_narrow),
                            rules,
                        )
                        self.assertFalse(skip_verify)
                        verify_cjk_widths(
                            font,
                            font_config,
                            f"case-{idx}",
                            skip_verify,
                            cjk_narrow,
                            rules,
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

    def test_custom_width_equal_to_original_latin_is_not_retransformed(self) -> None:
        rules = (CJKNarrowedGlyphWidthRule(width=600, ranges=((0xAC00, 0xD7A3),)),)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for width_mode, exp_latin in (("slim", 500), ("narrow", 550)):
                with self.subTest(width=width_mode):
                    font_config = ResolvedConfig()
                    font_config.feature.width = width_mode
                    font = self._build_width_and_composite_font(
                        root / f"latin-eq-{width_mode}.ttf"
                    )
                    try:
                        skip_verify = apply_cjk_width_transform(
                            font,
                            font_config,
                            CJKCommonBuildOptions(narrow=True),
                            rules,
                        )
                        verify_cjk_widths(
                            font,
                            font_config,
                            f"latin-eq-{width_mode}",
                            skip_verify,
                            True,
                            rules,
                        )
                        font = roundtrip_font(
                            font, root / f"latin-eq-{width_mode}-out.ttf"
                        )
                        self.assertEqual(font["hmtx"]["A"][0], exp_latin)
                        self.assertEqual(font["hmtx"]["uni4E00"][0], 1000)
                        self.assertEqual(font["hmtx"]["uniAC00"][0], 600)
                        self.assertEqual(font["hmtx"]["markZero"][0], 0)
                        self.assertFalse(bool(font.table("post").isFixedPitch))
                    finally:
                        font.close()

    def test_custom_width_matching_no_glyphs_preserves_slim_monospace(self) -> None:
        unmatched_rules = (
            CJKNarrowedGlyphWidthRule(width=900, ranges=((0xF900, 0xF910),)),
        )
        font_config = ResolvedConfig()
        font_config.feature.width = "slim"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font = self._build_width_and_composite_font(root / "unmatched.ttf")
            try:
                skip_verify = apply_cjk_width_transform(
                    font,
                    font_config,
                    CJKCommonBuildOptions(narrow=True),
                    unmatched_rules,
                )
                verify_cjk_widths(
                    font, font_config, "unmatched", skip_verify, True, unmatched_rules
                )
                font = roundtrip_font(font, root / "unmatched-out.ttf")
                self.assertEqual(font["hmtx"]["A"][0], 500)
                self.assertEqual(font["hmtx"]["uni4E00"][0], 1000)
                self.assertEqual(font["hmtx"]["uniAC00"][0], 1000)
                self.assertTrue(bool(font.table("post").isFixedPitch))
                self.assertEqual(font.table("OS/2").panose.bProportion, 9)
                self.assertEqual(font.table("hhea").advanceWidthMax, 1000)
            finally:
                font.close()

    def test_verify_cjk_widths_rejects_unmatched_glyph_with_custom_width(self) -> None:
        rules = (CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),)
        font_config = ResolvedConfig()
        with tempfile.TemporaryDirectory() as tmp:
            font = self._build_width_and_composite_font(Path(tmp) / "bad.ttf")
            try:
                apply_cjk_width_transform(
                    font, font_config, CJKCommonBuildOptions(narrow=True), rules
                )
                # Corrupt an unmatched Hanzi glyph to 900; verification must reject it.
                font["hmtx"]["uni4E00"] = (900, font["hmtx"]["uni4E00"][1])
                with self.assertRaisesRegex(Exception, "uni4E00"):
                    verify_cjk_widths(font, font_config, "bad", False, True, rules)
            finally:
                font.close()

    def test_composite_geometry_bounds_lsb_and_roundtrip(self) -> None:
        rules = (CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),)
        font_config = ResolvedConfig()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font = self._build_width_and_composite_font(root / "comp.ttf")
            try:
                apply_cjk_width_transform(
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

                # Same-target composite (uni4E01 -> uni4E00, delta=-100): stays composite,
                # shifted once (100+50-100 = 50, NOT -50).
                self.assertTrue(glyf["uni4E01"].isComposite())
                self.assertEqual(hmtx["uni4E01"], (1000, 50))
                self.assertEqual(
                    glyph_coordinates(font, "uni4E01"),
                    [(50, 120), (1050, 120), (1050, 820), (50, 820)],
                )

                # Multi-level nested composite (uni4E02 -> uni4E01 -> uni4E00): stays composite,
                # shifted once (100+50+25-100 = 75).
                self.assertTrue(glyf["uni4E02"].isComposite())
                self.assertEqual(hmtx["uni4E02"], (1000, 75))
                self.assertEqual(
                    glyph_coordinates(font, "uni4E02"),
                    [(75, 130), (1075, 130), (1075, 830), (75, 830)],
                )

                # Composite with zero-width component (uni4E03 -> uni4E00 + markZero):
                # markZero (500..700) shifts by -100 -> 400..600 to stay centered.
                self.assertTrue(glyf["uni4E03"].isComposite())
                self.assertEqual(hmtx["uni4E03"], (1000, 0))
                coords_4e03 = glyph_coordinates(font, "uni4E03")
                mark_xs = [x for x, y in coords_4e03 if y == 850]
                self.assertEqual((min(mark_xs), max(mark_xs)), (400, 600))
                self.assertEqual(hmtx["markZero"], (0, 500))

                # Different-target composite (uniAC01 900 -> uni4E00 1000): decomposed,
                # shifted by delta=-150 (150-150=0..1000).
                self.assertFalse(glyf["uniAC01"].isComposite())
                self.assertEqual(hmtx["uniAC01"], (900, 0))
                self.assertEqual(
                    glyph_coordinates(font, "uniAC01"),
                    [(0, 100), (1000, 100), (1000, 800), (0, 800)],
                )

                # Same-target Hangul composite (uniAC02 900 -> uniAC00 900): stays composite,
                # shifted once by -150 (150+30-150 = 30).
                self.assertTrue(glyf["uniAC02"].isComposite())
                self.assertEqual(hmtx["uniAC02"], (900, 30))
                self.assertEqual(
                    glyph_coordinates(font, "uniAC02"),
                    [(30, 100), (930, 100), (930, 800), (30, 800)],
                )

                # Separate punctuation scale (0.8) updates LSB to match actual xMin.
                # uni3001: [100..300] * 0.8 = [80..240], delta = (1000 - 960)/2 = 20 -> [100..260].
                self.assertEqual(glyf["uni3001"].xMin, 100)
                self.assertEqual(hmtx["uni3001"], (1000, 100))

                # Special punctuation (quoteleft.full) keeps its own scale/translation and exact LSB.
                self.assertEqual(hmtx["quoteleft.full"][0], 1000)
                self.assertEqual(hmtx["quoteleft.full"][1], glyf["quoteleft.full"].xMin)
            finally:
                font.close()

    def test_overlapping_and_shared_glyph_narrowed_width_rules_later_wins(self) -> None:
        # 0xAC00 and 0xAC03 both map to uniAC00; later rule overrides earlier rule.
        rules = (
            CJKNarrowedGlyphWidthRule(width=900, ranges=((0xAC00, 0xD7A3),)),
            CJKNarrowedGlyphWidthRule(width=850, ranges=((0xAC03, 0xAC03),)),
        )
        font_config = ResolvedConfig()
        with tempfile.TemporaryDirectory() as tmp:
            font = self._build_width_and_composite_font(Path(tmp) / "overlap.ttf")
            try:
                apply_cjk_width_transform(
                    font, font_config, CJKCommonBuildOptions(narrow=True), rules
                )
                self.assertEqual(font["hmtx"]["uniAC00"][0], 850)
                self.assertEqual(font["hmtx"]["uniAC01"][0], 900)
            finally:
                font.close()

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

    def test_googlefonts_meta_updates_googlefonts_outputs_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ttf_path = root / "MapleMono-Regular.ttf"
            static_path = root / "MapleMono-Bold.ttf"
            woff2_path = root / "MapleMono[wght].woff2"
            debug_path = root / "MapleMonoDebug-Regular.ttf"
            self._write_font(ttf_path, "Maple Mono", meta=("Old", "Old"))
            self._write_font(static_path, "Maple Mono Bold")
            self._write_font(woff2_path, "Maple Mono", flavor="woff2")
            self._write_font(debug_path, "Maple Mono Debug")
            debug_bytes = debug_path.read_bytes()

            updated = apply_googlefonts_meta((root,))

            self.assertCountEqual(updated, (ttf_path, static_path, woff2_path))
            self._assert_meta_table(ttf_path)
            self._assert_meta_table(static_path)
            self._assert_meta_table(woff2_path)
            self.assertEqual(debug_path.read_bytes(), debug_bytes)

    def test_googlefonts_run_applies_meta_after_successful_build(self) -> None:
        with (
            patch.object(googlefonts, "run_gftools_builder") as build,
            patch.object(googlefonts, "apply_googlefonts_meta") as apply_meta,
        ):
            googlefonts.run(Namespace(rebuild=False, qa=False))

        build.assert_called_once_with()
        apply_meta.assert_called_once_with()

    def _write_font(
        self,
        path: Path,
        family_name: str,
        *,
        flavor: str | None = None,
        meta: tuple[str, str] | None = None,
    ) -> None:
        source_path = path.with_suffix(".source.ttf")
        font = build_test_font(source_path)
        name_table = cast("Any", font["name"])
        for record in list(name_table.names):
            if record.nameID == 1:
                name_table.setName(
                    family_name,
                    record.nameID,
                    record.platformID,
                    record.platEncID,
                    record.langID,
                )
        if meta is not None:
            set_meta_table(font, *meta)
        if flavor is not None:
            font.flavor = flavor
        try:
            font.save(path)
        finally:
            font.close()

    def _assert_meta_table(self, path: Path) -> None:
        font = load_font(path)
        try:
            self.assertEqual(
                cast("MetaTable", font["meta"]).data,
                {
                    "dlng": DESIGN_LANGUAGES,
                    "slng": SUPPORTED_LANGUAGES,
                },
            )
        finally:
            font.close()


if __name__ == "__main__":
    unittest.main()
