from __future__ import annotations

import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from fontTools.varLib.builder import buildVarData, buildVarRegionList, buildVarStore

from scripts.cjk.config.models import (
    CJKBuildConfig,
    CJKSourceConfig,
    CJKTransformConfig,
)
from scripts.cjk.master_transform import apply_source_master_transform
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.variable import merge_masters_into_vf, merge_vf
from scripts.tests.cjk_fixture import write_tiny_cjk_vf
from scripts.tests.helpers import scratch
from scripts.tests.test_merge import make_font


def _make_master(flags_val: int, split_contour: bool = False) -> TTFont:
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "base", "comp"])
    fb.setupCharacterMap({0xE201: "base", 0xE202: "comp"})
    pen = TTGlyphPen(None)
    if not split_contour:
        for i, pt in enumerate(
            [
                (0, 0),
                (0, 50),
                (0, 100),
                (50, 100),
                (100, 100),
                (100, 50),
                (100, 0),
                (50, 0),
            ]
        ):
            pen.moveTo(pt) if i == 0 else pen.lineTo(pt)
        pen.closePath()
    else:
        for i, pt in enumerate([(0, 0), (0, 50), (50, 50), (50, 0)]):
            pen.moveTo(pt) if i == 0 else pen.lineTo(pt)
        pen.closePath()
        for i, pt in enumerate([(60, 0), (60, 50), (100, 50), (100, 0)]):
            pen.moveTo(pt) if i == 0 else pen.lineTo(pt)
        pen.closePath()
    comp = Glyph()
    comp.numberOfContours = -1
    cc = GlyphComponent()
    cc.glyphName = "base"
    cc.x = 100
    cc.y = 0
    cc.flags = flags_val | 0x0002
    cc.transform = [[0.5, 0], [0, 1.0]]
    comp.components = [cc]
    fb.setupGlyf({".notdef": Glyph(), "base": pen.glyph(), "comp": comp})
    fb.setupHorizontalMetrics({".notdef": (500, 0), "base": (500, 0), "comp": (500, 0)})
    fb.setupHorizontalHeader()
    fb.setupNameTable({"familyName": "T", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    buf = BytesIO()
    fb.font.save(buf)
    return TTFont(BytesIO(buf.getvalue()))


class VariableMergeTest(unittest.TestCase):
    def test_scaled_component_receives_the_full_translation(self) -> None:
        config = CJKBuildConfig(
            source=CJKSourceConfig(path=Path("unused"), masters={}),
            transform=CJKTransformConfig(x_shift=100),
        )
        with _make_master(0x1000) as font:
            glyf = font["glyf"]
            for name in ("base", "comp"):
                program = ttProgram.Program()
                program.fromBytecode(b"\x00")
                glyf[name].program = program
            apply_source_master_transform(font, config)
            self.assertEqual(glyf["base"].xMin, 100)
            self.assertEqual(glyf["comp"].getCoordinates(glyf)[0][0], (200, 0))
            self.assertEqual(glyf["base"].program.getBytecode(), b"")
            self.assertEqual(glyf["comp"].program.getBytecode(), b"")

    def test_fallback_preserves_nonzero_hvar_on_noop_and_rejects_additions(
        self,
    ) -> None:
        with (
            scratch() as tmp,
            patch("scripts.font_ops.variable.load_native_module", return_value=None),
        ):
            path = Path(tmp) / "base.ttf"
            write_tiny_cjk_vf(path, light_x=50, regular_x=100, bold_x=150)
            with load_font(path) as base, load_font(path) as donor:
                table = base["HVAR"].table
                table.VarStore = buildVarStore(
                    buildVarRegionList([{"wght": (0, 1, 1)}], ["wght"]),
                    [buildVarData([0], [[100]])],
                )
                original = base.getTableData("HVAR")
                merged, added, count = merge_vf(base, donor)
                self.assertEqual((added, count), ([], 0))
                self.assertEqual(merged.getTableData("HVAR"), original)
                self.assertEqual(
                    merge_masters_into_vf(base, donor, donor, donor), ([], 0)
                )
                self.assertEqual(base.getTableData("HVAR"), original)

                for subtable in donor["cmap"].tables:
                    if subtable.isUnicode():
                        subtable.cmap[0x41] = "uni4E01"
                with self.assertRaisesRegex(
                    ValueError, "base font contains nonzero HVAR"
                ):
                    merge_vf(base, donor)
                with self.assertRaisesRegex(
                    ValueError, "base font contains nonzero HVAR"
                ):
                    merge_masters_into_vf(base, donor, donor, donor)
                self.assertEqual(base.getTableData("HVAR"), original)
                self.assertNotIn(0x41, base.getBestCmap() or {})
                with (
                    load_font(path) as clean,
                    self.assertRaisesRegex(ValueError, "must be static"),
                ):
                    merge_masters_into_vf(clean, donor, donor, donor)

    def test_zero_hvar_does_not_expose_a_masked_advance(self) -> None:
        with (
            scratch() as tmp,
            patch("scripts.font_ops.variable.load_native_module", return_value=None),
        ):
            path, donor_path = Path(tmp) / "base.ttf", Path(tmp) / "donor.ttf"
            write_tiny_cjk_vf(path, light_x=50, regular_x=100, bold_x=150)
            make_font(donor_path, {"icon": 0xF0001})
            with load_font(path) as base, load_font(donor_path) as donor:
                variation = next(
                    v
                    for v in base["gvar"].variations["uni4E01"]
                    if v.axes["wght"][1] > 0
                )
                variation.coordinates[-3] = (100, 0)
                with self.assertRaisesRegex(
                    ValueError, "HVAR masks a nonzero gvar advance"
                ):
                    merge_masters_into_vf(base, donor, donor, donor)

    def test_native_master_glue_and_fallback_agree_on_os2_and_metric_tables(
        self,
    ) -> None:
        with scratch() as tmp:
            base_path, donor_path = Path(tmp) / "base.ttf", Path(tmp) / "donor.ttf"
            write_tiny_cjk_vf(base_path, light_x=50, regular_x=100, bold_x=150)
            make_font(donor_path, {"icon": 0xF0001, "cyrillic": ord("Б")})
            with (
                load_font(base_path) as base,
                load_font(donor_path) as donor,
                patch(
                    "scripts.font_ops.variable.load_native_module", return_value=None
                ),
            ):
                added, count = merge_masters_into_vf(base, donor, donor, donor)
                self.assertIn(90, base["OS/2"].getUnicodeRanges())
                self.assertIn(2, base["OS/2"].getCodePageRanges())
                self.assertNotIn("HVAR", base)
                stream = BytesIO()
                base.save(stream)
            with (
                load_font(base_path) as base,
                load_font(donor_path) as donor,
                patch("scripts.font_ops.variable.load_native_module") as load_native,
            ):
                # Exercise the wrapper's table transfer independently of wheel availability.
                fn = load_native.return_value.merge_masters_into_vf
                fn.return_value = stream.getvalue(), added, count
                self.assertEqual(
                    merge_masters_into_vf(base, donor, donor, donor), (added, count)
                )
                self.assertIn(90, base["OS/2"].getUnicodeRanges())
                self.assertIn(2, base["OS/2"].getCodePageRanges())
                self.assertNotIn("HVAR", base)

                with TTFont(base_path) as unchanged:
                    raw = base_path.read_bytes()
                    fn.return_value = raw, [], 0
                    self.assertEqual(
                        merge_masters_into_vf(unchanged, donor, donor, donor), ([], 0)
                    )
                    with TTFont(BytesIO(raw)) as original:
                        self.assertEqual(
                            unchanged.getTableData("HVAR"),
                            original.getTableData("HVAR"),
                        )

    def test_merge_masters_rejects_mismatched_topology_and_offset_flags(self) -> None:
        with (
            scratch() as tmp,
            patch("scripts.font_ops.variable.load_native_module", return_value=None),
        ):
            base_path = Path(tmp) / "base.ttf"
            write_tiny_cjk_vf(base_path, light_x=50, regular_x=100, bold_x=150)
            with (
                load_font(base_path) as base,
                _make_master(0x0800) as reg,
                _make_master(0x1000) as mn_bad_flag,
                _make_master(0x0800, split_contour=True) as mn_bad_topo,
            ):
                with (
                    _make_master(0x0800) as mn,
                    _make_master(0x0800) as mx,
                    load_font(base_path) as valid,
                ):
                    self.assertEqual(
                        merge_masters_into_vf(valid, mn, reg, mx), (["base", "comp"], 2)
                    )
                with self.assertRaisesRegex(
                    ValueError, "incompatible topology for comp"
                ):
                    merge_masters_into_vf(base, mn_bad_flag, reg, reg)
                with self.assertRaisesRegex(
                    ValueError, "incompatible topology for base"
                ):
                    merge_masters_into_vf(base, mn_bad_topo, reg, reg)
