from __future__ import annotations

import math
import unittest
from pathlib import Path
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.transform import Transform
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from ufo2ft.filters.cubicToQuadratic import CubicToQuadraticFilter
from ufoLib2 import Font as UFOFont

from scripts.config.base import (
    BuildMetricsConfig,
    FeatureBuildConfig,
    ResolvedConfig,
)
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.transform.cjk import change_glyph_width_or_scale
from scripts.font_ops.transform.glyph import (
    SmartWidthThickenFilter,
    _apply_smart_thicken,
    _calculate_normal,
    reduce_glyph_side_bearings,
    scale_ufo_width,
    smart_change_width,
)
from scripts.pipeline.format.cjk.postprocess import (
    _finalize_cjk_width_metadata,
    apply_cjk_metrics,
)
from scripts.pipeline.format.cjk.variable import _postprocess_cjk_variable_font
from scripts.pipeline.selection import cjk_outputs
from scripts.tests.cjk_fixture import write_tiny_cjk_vf
from scripts.tests.helpers import resolve, scratch


def _rect_glyph(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    """Create a clockwise TrueType rectangular outer contour."""
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()
    return pen.glyph()


def _composite_glyph(
    components: list[tuple[str, int, int, list[list[float]] | None]],
) -> Glyph:
    glyph = Glyph()
    glyph.numberOfContours = -1
    glyph.components = []
    for base_name, x, y, matrix in components:
        comp = GlyphComponent()
        comp.glyphName = base_name
        comp.x = x
        comp.y = y
        comp.flags = 0x0002  # ARGS_ARE_XY_VALUES
        if matrix is not None:
            comp.transform = matrix
        glyph.components.append(comp)
    return glyph


def _build_test_ttfont(
    glyphs: dict[str, Glyph],
    metrics: dict[str, tuple[int, int]],
    glyph_order: list[str] | None = None,
) -> TTFont:
    order = glyph_order or list(glyphs.keys())
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    with scratch() as tmp:
        path = Path(tmp) / "test.ttf"
        fb.font.save(path)
        return load_font(path, decompile=True)


def _build_test_ufo() -> UFOFont:
    ufo = UFOFont()
    ufo.info.unitsPerEm = 1000
    g = ufo.newGlyph("A")
    g.width = 600
    pen = g.getPen()
    pen.moveTo((100, 0))
    pen.lineTo((100, 700))
    pen.lineTo((500, 700))
    pen.lineTo((500, 0))
    pen.closePath()
    g.appendAnchor({"name": "top", "x": 300, "y": 700})

    other = ufo.newGlyph("Wide")
    other.width = 1200
    pen = other.getPen()
    pen.moveTo((100, 0))
    pen.lineTo((100, 700))
    pen.lineTo((1100, 700))
    pen.lineTo((1100, 0))
    pen.closePath()
    return ufo


class TestSmartChangeWidth(unittest.TestCase):
    def test_rejects_non_positive_widths(self) -> None:
        font = _build_test_ttfont(
            {".notdef": Glyph(), "A": _rect_glyph(100, 0, 500, 700)},
            {".notdef": (600, 0), "A": (600, 100)},
        )
        with self.assertRaises(ValueError):
            smart_change_width(font, target_width=540, original_ref_width=0)
        with self.assertRaises(ValueError):
            smart_change_width(font, target_width=0, original_ref_width=600)
        with self.assertRaises(ValueError):
            smart_change_width(font, target_width=-100, original_ref_width=600)

    def test_identity_returns_without_modifying_metrics(self) -> None:
        font = _build_test_ttfont(
            {".notdef": Glyph(), "A": _rect_glyph(100, 0, 500, 700)},
            {".notdef": (600, 0), "A": (600, 100)},
        )
        before_coords = list(font["glyf"]["A"].coordinates.array)
        smart_change_width(font, target_width=600, original_ref_width=600)
        self.assertEqual(list(font["glyf"]["A"].coordinates.array), before_coords)
        self.assertEqual(font["hmtx"]["A"], (600, 100))

    def test_empty_target_glyphs_is_noop(self) -> None:
        font = _build_test_ttfont(
            {".notdef": Glyph(), "A": _rect_glyph(100, 0, 500, 700)},
            {".notdef": (600, 0), "A": (600, 100)},
        )
        smart_change_width(
            font, target_width=540, original_ref_width=600, target_glyphs=[]
        )
        self.assertEqual(font["hmtx"]["A"], (600, 100))

    def test_target_glyphs_list_subset_and_zero_width(self) -> None:
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "A": _rect_glyph(100, 0, 500, 700),
                "B": _rect_glyph(100, 0, 500, 700),
                "mark": _rect_glyph(-100, 700, 100, 800),
            },
            {
                ".notdef": (600, 0),
                "A": (600, 100),
                "B": (600, 100),
                "mark": (0, -100),
            },
        )
        smart_change_width(
            font,
            target_width=540,
            original_ref_width=600,
            scale_zero_width=False,
            target_glyphs=["A", "mark"],
        )
        self.assertEqual(font["hmtx"]["A"][0], 540)
        self.assertEqual(font["hmtx"]["B"][0], 600)
        self.assertEqual(font["hmtx"]["mark"], (0, -100))

    def test_composite_bounds_and_lsb_updated_once(self) -> None:
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "base": _rect_glyph(100, 0, 500, 700),
                "comp": _composite_glyph([("base", 20, 0, None)]),
            },
            {
                ".notdef": (600, 0),
                "base": (600, 100),
                "comp": (600, 120),
            },
            glyph_order=[".notdef", "comp", "base"],
        )
        smart_change_width(font, target_width=540, original_ref_width=600)
        base = font["glyf"]["base"]
        comp = font["glyf"]["comp"]
        self.assertEqual(font["hmtx"]["base"][0], 540)
        self.assertEqual(font["hmtx"]["comp"][0], 540)
        expected_x_min = base.xMin + comp.components[0].x
        self.assertEqual(comp.xMin, expected_x_min)
        self.assertEqual(font["hmtx"]["comp"][1], expected_x_min)


class TestScaleUfoWidth(unittest.TestCase):
    def test_validates_target_width_and_scales_matching_glyphs(self) -> None:
        ufo = _build_test_ufo()
        with self.assertRaises(ValueError):
            scale_ufo_width(ufo, target_width=0, original_ref_width=600)
        with self.assertRaises(ValueError):
            scale_ufo_width(ufo, target_width=-50, original_ref_width=600)

        scale_ufo_width(ufo, target_width=600, original_ref_width=600)
        self.assertEqual(ufo["A"].width, 600)

        scale_ufo_width(ufo, target_width=540, original_ref_width=600)
        self.assertEqual(ufo["A"].width, 540)
        self.assertAlmostEqual(ufo["A"].anchors[0].x, 270.0)
        self.assertEqual(ufo["Wide"].width, 1200)

    def test_compensates_rotated_and_sheared_component_matrices(self) -> None:
        ufo = UFOFont()
        ufo.info.unitsPerEm = 1000
        base = ufo.newGlyph("base")
        base.width = 600
        pen = base.getPen()
        pen.moveTo((100, 50))
        pen.lineTo((100, 250))
        pen.lineTo((300, 250))
        pen.lineTo((300, 50))
        pen.closePath()

        rot_matrix = Transform(
            0.9961947, 0.0871557, -0.0871557, 0.9961947, 100.0, -20.0
        )
        rot_comp = ufo.newGlyph("rotated")
        rot_comp.width = 600
        rot_comp.getPen().addComponent("base", rot_matrix)

        shear_matrix = Transform(1.0, 0.0, 0.1781812, 1.0, 527.0, 0.0)
        shear_comp = ufo.newGlyph("sheared")
        shear_comp.width = 600
        shear_comp.getPen().addComponent("base", shear_matrix)

        before_rot = [rot_matrix.transformPoint((p.x, p.y)) for p in base[0]]
        before_shear = [shear_matrix.transformPoint((p.x, p.y)) for p in base[0]]

        scale_x = 550 / 600
        scale_ufo_width(ufo, target_width=550, original_ref_width=600)

        new_rot_t = ufo["rotated"].components[0].transformation
        after_rot = [new_rot_t.transformPoint((p.x, p.y)) for p in ufo["base"][0]]
        for (bx, by), (ax, ay) in zip(before_rot, after_rot, strict=True):
            self.assertAlmostEqual(ax, bx * scale_x, places=6)
            self.assertAlmostEqual(ay, by, places=6)

        new_shear_t = ufo["sheared"].components[0].transformation
        after_shear = [new_shear_t.transformPoint((p.x, p.y)) for p in ufo["base"][0]]
        for (bx, by), (ax, ay) in zip(before_shear, after_shear, strict=True):
            self.assertAlmostEqual(ax, bx * scale_x, places=6)
            self.assertAlmostEqual(ay, by, places=6)


class TestAvgCharWidthAndCjk(unittest.TestCase):
    def test_nf_propo_does_not_change_plain_cjk_pitch(self) -> None:
        cfg = resolve("--cjk", "cn", "--nf-propo", "--cjk-both")
        nf, plain = cjk_outputs(cfg)
        for output, fixed in ((nf, False), (plain, True)):
            with _build_test_ttfont(
                {".notdef": Glyph()}, {".notdef": (600, 0)}
            ) as font:
                font.table("post").isFixedPitch = True
                font.table("OS/2").panose.bProportion = 9
                _finalize_cjk_width_metadata(font, cfg, is_nf_propo=output.is_nf_propo)
                self.assertEqual(font.table("post").isFixedPitch, fixed)
                self.assertEqual(
                    font.table("OS/2").panose.bProportion, 9 if fixed else 0
                )

    def test_change_glyph_width_or_scale_updates_cjk_width(self) -> None:
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "uni4E00": _rect_glyph(100, 100, 1100, 900),
            },
            {".notdef": (600, 0), "uni4E00": (1200, 100)},
        )
        change_glyph_width_or_scale(
            font=font,
            match_width=1200,
            target_width=1000,
            scale_factor=(1.0, 1.0),
        )
        self.assertEqual(font["hmtx"]["uni4E00"], (1000, 0))
        self.assertEqual(font["glyf"]["uni4E00"].xMin, 0)
        self.assertEqual(font["glyf"]["uni4E00"].xMax, 1000)

    @patch(
        "scripts.font_ops.transform.cjk._try_native_change_glyph_width_or_scale",
        return_value=False,
    )
    def test_cjk_unmatched_composite_keeps_its_outline(self, _native: object) -> None:
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "base": _rect_glyph(30, 0, 80, 50),
                "mark": _rect_glyph(10, 0, 30, 40),
                "marked": _composite_glyph([("mark", 0, 0, None)]),
                "unmatched": _composite_glyph([("base", 20, 0, None)]),
                "nested": _composite_glyph([("unmatched", 10, 0, None)]),
            },
            {
                ".notdef": (500, 0),
                "base": (1000, 30),
                "mark": (0, 10),
                "marked": (500, 10),
                "unmatched": (500, 45),
                "nested": (500, 55),
            },
        )
        glyf = font["glyf"]
        before = {
            name: list(glyf[name].getCoordinates(glyf)[0])
            for name in ("unmatched", "nested", "marked")
        }
        change_glyph_width_or_scale(
            font, 1000, 1200, (1.0, 1.0), special_names=["mark"]
        )
        self.assertEqual(glyf["mark"].xMin, 12)
        self.assertEqual(glyf["base"].xMin, 130)
        for name, points in before.items():
            self.assertEqual(list(glyf[name].getCoordinates(glyf)[0]), points)
        self.assertEqual(font["hmtx"]["unmatched"], (500, 45))
        self.assertEqual(font["hmtx"]["nested"], (500, 55))

    @patch(
        "scripts.font_ops.transform.cjk._try_native_change_glyph_width_or_scale",
        return_value=False,
    )
    def test_cjk_rejects_gvar_and_scales_zero_width_special_glyphs(
        self, _native: object
    ) -> None:
        font = _build_test_ttfont(
            {".notdef": Glyph(), "sp": _rect_glyph(10, 0, 110, 100)},
            {".notdef": (500, 0), "sp": (0, 10)},
        )
        change_glyph_width_or_scale(font, 1000, 1200, (1.0, 1.0), special_names=["sp"])
        self.assertEqual(font["glyf"]["sp"].xMin, 12)
        self.assertEqual(font["glyf"]["sp"].xMax, 132)

        with scratch() as tmp:
            vf_path = Path(tmp) / "vf.ttf"
            write_tiny_cjk_vf(vf_path, light_x=50, regular_x=100, bold_x=150)
            with (
                TTFont(vf_path) as vf,
                self.assertRaisesRegex(ValueError, "instantiate the variable font"),
            ):
                change_glyph_width_or_scale(vf, 1000, 1200, (0.9, 1.0))

    def test_x_avg_char_width_uses_cell_width(self) -> None:
        cfg = ResolvedConfig(
            feature=FeatureBuildConfig(width="default"),
            metrics=BuildMetricsConfig(glyph_width=580),
        )
        font = _build_test_ttfont(
            {".notdef": Glyph(), "A": _rect_glyph(100, 0, 480, 700)},
            {".notdef": (580, 0), "A": (580, 100)},
        )
        apply_cjk_metrics(font, cfg)
        self.assertEqual(font["OS/2"].xAvgCharWidth, 580)

        font2 = _build_test_ttfont(
            {".notdef": Glyph(), "A": _rect_glyph(100, 0, 480, 700)},
            {".notdef": (580, 0), "A": (580, 100)},
        )
        _postprocess_cjk_variable_font(font2, cfg, is_proportional=False)
        self.assertEqual(font2["OS/2"].xAvgCharWidth, 580)

    def test_reduce_glyph_side_bearings_simple_glyph(self) -> None:
        font = _build_test_ttfont(
            {".notdef": Glyph(), "han": _rect_glyph(200, 0, 1000, 800)},
            {".notdef": (600, 0), "han": (1200, 200)},
        )
        reduce_glyph_side_bearings(font, ["han"], {1200: 1000})
        self.assertEqual(font["hmtx"]["han"], (1000, 100))
        self.assertEqual(font["glyf"]["han"].xMin, 100)
        self.assertEqual(font["glyf"]["han"].xMax, 900)

    def test_reduce_glyph_side_bearings_syncs_composite_lsb_and_external_refs(
        self,
    ) -> None:
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "child": _rect_glyph(200, 0, 1000, 800),
                "flipped": _composite_glyph(
                    [("child", 1200, 0, [[-1.0, 0.0], [0.0, 1.0]])]
                ),
                "external": _composite_glyph([("child", 50, 0, None)]),
            },
            {
                ".notdef": (600, 0),
                "child": (1200, 200),
                "flipped": (1200, 200),
                "external": (800, 250),
            },
        )
        reduce_glyph_side_bearings(font, ["child", "flipped"], {1200: 1000})
        glyf = font["glyf"]
        hmtx = font["hmtx"]
        self.assertEqual(hmtx["flipped"], (1000, glyf["flipped"].xMin))
        self.assertEqual(glyf["external"].xMin, 250)
        self.assertEqual(glyf["external"].xMax, 1050)
        self.assertEqual(hmtx["external"], (800, 250))

    def test_smart_thicken_filter_runs_on_matching_width(self) -> None:
        ufo = _build_test_ufo()
        ufo["A"].width = 540
        flt = SmartWidthThickenFilter(target_width=540, original_ref_width=600)
        modified = flt(ufo)
        self.assertIn("A", modified)
        self.assertNotIn("Wide", modified)
        pts = [(p.x, p.y) for p in ufo["A"][0]]
        self.assertEqual(len(pts), 4)

    def test_apply_smart_thicken_handles_short_and_degenerate_contours(self) -> None:
        short = [(0.0, 0.0), (10.0, 0.0)]
        self.assertEqual(_apply_smart_thicken(short, 0.1), short)
        flat = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)]
        self.assertEqual(_apply_smart_thicken(flat, 0.1), flat)

    def test_calculate_normal_is_edge_length_independent(self) -> None:
        nx, ny = _calculate_normal((0.0, 0.0), (0.0, 600.0), (10.0, 600.0))
        expected = math.sqrt(0.5)
        self.assertAlmostEqual(nx, -expected, places=6)
        self.assertAlmostEqual(ny, expected, places=6)

    def test_smart_thicken_filter_thickens_both_windings_on_repo_o(self) -> None:
        repo_ufo_path = (
            Path(__file__).resolve().parents[2] / "sources" / "MapleMono-Regular.ufo"
        )
        source_ufo = UFOFont.open(repo_ufo_path, validate=False)
        try:
            for reverse in (False, True):
                sub = UFOFont()
                sub.info.unitsPerEm = source_ufo.info.unitsPerEm
                glyph = source_ufo["O"].copy()
                glyph.width = 540
                sub.addGlyph(glyph)
                if reverse:
                    CubicToQuadraticFilter(reverseDirection=True)(sub)
                before = [(min(p.x for p in c), max(p.x for p in c)) for c in sub["O"]]
                SmartWidthThickenFilter(target_width=540, original_ref_width=600)(sub)
                after = [(min(p.x for p in c), max(p.x for p in c)) for c in sub["O"]]
                # Contour 0 is inner hole (must shrink), contour 1 is outer (must expand).
                self.assertGreater(after[0][0], before[0][0])
                self.assertLess(after[0][1], before[0][1])
                self.assertLess(after[1][0], before[1][0])
                self.assertGreater(after[1][1], before[1][1])
        finally:
            source_ufo.close()

    def test_smart_change_width_uniform_scale_skips_thickening(self) -> None:
        font = _build_test_ttfont(
            {".notdef": Glyph(), "box": _rect_glyph(100, 0, 500, 600)},
            {".notdef": (600, 0), "box": (600, 100)},
        )
        smart_change_width(
            font, target_width=540, original_ref_width=600, also_scale_y=True
        )
        box = font["glyf"]["box"]
        self.assertEqual((box.xMin, box.yMin, box.xMax, box.yMax), (90, 0, 450, 540))

    def test_smart_change_width_thickens_ccw_and_cw_outer_equally(self) -> None:
        ccw_pen = TTGlyphPen(None)
        ccw_pen.moveTo((100, 0))
        ccw_pen.lineTo((500, 0))
        ccw_pen.lineTo((500, 600))
        ccw_pen.lineTo((100, 600))
        ccw_pen.closePath()
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "cw": _rect_glyph(100, 0, 500, 600),
                "ccw": ccw_pen.glyph(),
            },
            {".notdef": (600, 0), "cw": (600, 100), "ccw": (600, 100)},
        )
        smart_change_width(font, target_width=540, original_ref_width=600)
        cw = font["glyf"]["cw"]
        ccw = font["glyf"]["ccw"]
        self.assertEqual(
            (cw.xMin, cw.yMin, cw.xMax, cw.yMax),
            (ccw.xMin, ccw.yMin, ccw.xMax, ccw.yMax),
        )
        # Scaled outer x-bounds without thickening would be (90, 450).
        self.assertLess(cw.xMin, 90)
        self.assertGreater(cw.xMax, 450)

    def test_cjk_special_punctuation_matches_non_thickening_behavior(self) -> None:
        font = _build_test_ttfont(
            {
                ".notdef": Glyph(),
                "quoteleft.full": _rect_glyph(100, 0, 500, 600),
            },
            {".notdef": (600, 0), "quoteleft.full": (1200, 100)},
        )
        change_glyph_width_or_scale(
            font=font,
            match_width=1200,
            target_width=1000,
            scale_factor=(1.0, 1.0),
            special_names=["quoteleft.full"],
        )
        q = font["glyf"]["quoteleft.full"]
        # Pure horizontal scale (5/6) with zero thickening keeps exact vertical bounds.
        self.assertEqual((q.yMin, q.yMax), (0, 600))
        self.assertEqual(font["hmtx"]["quoteleft.full"][0], 1000)


if __name__ == "__main__":
    unittest.main()
