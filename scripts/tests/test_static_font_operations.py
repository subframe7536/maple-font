from __future__ import annotations

import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from fontTools.pens.ttGlyphPen import TTGlyphPen

from scripts.cjk.outlines import convert_cff_static_to_glyf
from scripts.cjk.source import convert_cff_master_files_to_glyf
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.merge import merge_ttfonts
from scripts.tests.helpers import ROOT, scratch
from scripts.tests.test_merge import make_font

CFF_FIXTURE = (
    ROOT / "crates" / "maple-font-core" / "tests" / "fixtures" / "cff_simple.otf"
)
VF_FIXTURE = ROOT / "sources" / "cjk" / "variable-source" / "MapleMono-CJK-Base-VF.ttf"
TT_SIGNATURE = b"\x00\x01\x00\x00"


class StaticFontOperationsTest(unittest.TestCase):
    def assert_glyf_sfnt(self, data: bytes) -> None:
        self.assertEqual(data[:4], TT_SIGNATURE)
        with TTFont(BytesIO(data)) as font:
            self.assertIn("glyf", font)
            self.assertIn("loca", font)
            self.assertNotIn("CFF ", font)
            self.assertNotIn("CFF2", font)
            self.assertEqual(font["maxp"].tableVersion, 0x00010000)

    def test_cff_to_glyf_signature_survives_final_save(self) -> None:
        with (
            load_font(CFF_FIXTURE) as font,
            patch("scripts.cjk.outlines.load_native_module", return_value=None),
        ):
            convert_cff_static_to_glyf(font)
            output = BytesIO()
            font.save(output)
        self.assert_glyf_sfnt(output.getvalue())

    def test_native_cff_tables_keep_signature_when_copied_into_python_font(
        self,
    ) -> None:
        # The native converter returns a complete TrueType font, but the Python
        # caller saves its original TTFont after copying the converted tables.
        with (
            load_font(CFF_FIXTURE) as font,
            patch("scripts.cjk.outlines.load_native_module", return_value=None),
        ):
            convert_cff_static_to_glyf(font)
            font.sfntVersion = TT_SIGNATURE.decode("latin-1")
            native_output = BytesIO()
            font.save(native_output)
        native = Mock()
        native.convert_cff_fonts_to_glyf.return_value = [native_output.getvalue()]
        with (
            load_font(CFF_FIXTURE) as font,
            patch("scripts.cjk.outlines.load_native_module", return_value=native),
        ):
            convert_cff_static_to_glyf(font)
            output = BytesIO()
            font.save(output)
        native.convert_cff_fonts_to_glyf.assert_called_once()
        self.assert_glyf_sfnt(output.getvalue())

    def test_parallel_cff_masters_have_truetype_signature(self) -> None:
        with scratch() as tmp, ThreadPoolExecutor(max_workers=1) as executor:
            input_path = str(CFF_FIXTURE)
            root = Path(tmp)
            outputs = (
                str(root / "min.ttf"),
                str(root / "default.ttf"),
                str(root / "max.ttf"),
            )
            convert_cff_master_files_to_glyf(
                (input_path, input_path, input_path), outputs, executor
            )
            for output in outputs:
                self.assert_glyf_sfnt(Path(output).read_bytes())

    @patch("scripts.font_ops.merge.load_native_module", return_value=None)
    def test_static_merge_rejects_either_variable_input(self, _loader: Mock) -> None:
        with scratch() as tmp:
            static = Path(tmp) / "base.ttf"
            make_font(static, {"A": 0x41})
            for base, extra in [(VF_FIXTURE, static), (static, VF_FIXTURE)]:
                with (
                    self.subTest(base=base),
                    self.assertRaisesRegex(
                        ValueError, "merge_vf.*merge_masters_into_vf"
                    ),
                ):
                    merge_ttfonts(str(base), str(extra)).close()

    @patch("scripts.font_ops.merge.load_native_module", return_value=None)
    def test_static_merge_removes_unflagged_overlap_only_on_request(
        self, _loader: Mock
    ) -> None:
        with scratch() as tmp:
            base, extra = Path(tmp) / "base.ttf", Path(tmp) / "extra.ttf"
            make_font(base, {"A": 0x41})
            make_font(extra, {"B": 0x42})
            pen = TTGlyphPen(None)
            for x in (0, 50):
                pen.moveTo((x, 0))
                pen.lineTo((x, 100))
                pen.lineTo((x + 100, 100))
                pen.lineTo((x + 100, 0))
                pen.closePath()
            with load_font(extra) as font:
                font["glyf"]["B"] = pen.glyph()
                font.save(extra)
            for remove, count in [(False, 2), (True, 1)]:
                with merge_ttfonts(
                    str(base), str(extra), remove_extra_overlaps=remove
                ) as font:
                    self.assertEqual(font["glyf"]["B"].numberOfContours, count)
