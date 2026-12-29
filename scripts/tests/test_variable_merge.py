from __future__ import annotations

import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fontTools.varLib.builder import buildVarData, buildVarRegionList, buildVarStore

from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.variable import merge_masters_into_vf, merge_vf
from scripts.tests.cjk_fixture import write_tiny_cjk_vf
from scripts.tests.helpers import scratch
from scripts.tests.test_merge import make_font


class VariableMergeTest(unittest.TestCase):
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
