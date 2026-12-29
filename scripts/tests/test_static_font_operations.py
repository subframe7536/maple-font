from __future__ import annotations

import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from fontTools.fontBuilder import FontBuilder, buildCmapSubTable
from fontTools.misc.psCharStrings import T2CharString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

from scripts.cjk.outlines import (
    convert_cff_master_files_to_glyf_tables_parallel,
    convert_cff_static_to_glyf,
)
from scripts.cjk.source import convert_cff_master_files_to_glyf
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.merge import merge_ttfonts
from scripts.font_ops.opentype import alias_codepoints
from scripts.tests.helpers import ROOT, scratch
from scripts.tests.test_merge import make_font


def _make_rect():
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 100))
    pen.lineTo((100, 100))
    pen.lineTo((100, 0))
    pen.closePath()
    return pen.glyph()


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

    def test_cff_seac_forward_reference_across_chunks(self) -> None:
        order = [".notdef", "Aacute", "A", "acute"]
        builder = FontBuilder(1000, isTTF=False)
        builder.setupGlyphOrder(order)
        builder.setupCharacterMap({65: "A", 193: "Aacute", 180: "acute"})
        builder.setupHorizontalMetrics(dict.fromkeys(order, (600, 0)))
        builder.setupHorizontalHeader(ascent=800, descent=-200)
        builder.setupNameTable({"familyName": "T", "styleName": "Regular"})
        builder.setupOS2()
        builder.setupPost()
        square = [0, 0, "rmoveto", 100, 0, 0, 100, -100, 0, "rlineto", "endchar"]
        builder.setupCFF(
            "T-Regular",
            {},
            {
                ".notdef": T2CharString(program=["endchar"]),
                "Aacute": T2CharString(program=[0, 200, 65, 194, "endchar"]),
                "A": T2CharString(program=square),
                "acute": T2CharString(program=square),
            },
            {},
        )
        with scratch() as tmp, ThreadPoolExecutor(max_workers=1) as executor:
            path = str(Path(tmp) / "forward.otf")
            builder.save(path)
            with (
                load_font(path) as font,
                patch("scripts.cjk.outlines.load_native_module", return_value=None),
            ):
                convert_cff_static_to_glyf(font)
                self.assertEqual(font["glyf"]["Aacute"].yMax, 300)
            tables = convert_cff_master_files_to_glyf_tables_parallel(
                (path, path, path), order, executor, chunk_size=2
            )
            for glyf in tables:
                self.assertTrue(glyf["Aacute"].isComposite())
                self.assertEqual(glyf["Aacute"].yMax, 300)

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

    @patch("scripts.font_ops.merge.load_native_module", return_value=None)
    def test_static_merge_remaps_renamed_composite_components(
        self, _loader: Mock
    ) -> None:
        with scratch() as tmp:
            base_path, extra_path = Path(tmp) / "b.ttf", Path(tmp) / "e.ttf"
            fbb = FontBuilder(1000, isTTF=True)
            fbb.setupGlyphOrder([".notdef", "shared"])
            fbb.setupCharacterMap({0x41: "shared"})
            fbb.setupGlyf({".notdef": Glyph(), "shared": _make_rect()})
            fbb.setupHorizontalMetrics({".notdef": (500, 0), "shared": (500, 0)})
            fbb.setupHorizontalHeader()
            fbb.setupNameTable({"familyName": "T", "styleName": "Regular"})
            fbb.setupOS2()
            fbb.setupPost()
            fbb.font.save(base_path)

            parent = Glyph()
            parent.numberOfContours = -1
            comp = GlyphComponent()
            comp.glyphName = "shared"
            comp.x = 0
            comp.y = 0
            comp.flags = 0x0002
            parent.components = [comp]
            fbe = FontBuilder(1000, isTTF=True)
            fbe.setupGlyphOrder([".notdef", "shared", "parent"])
            fbe.setupCharacterMap({0x42: "shared", 0x43: "parent"})
            fbe.setupGlyf(
                {".notdef": Glyph(), "shared": _make_rect(), "parent": parent}
            )
            fbe.setupHorizontalMetrics(
                {".notdef": (500, 0), "shared": (500, 0), "parent": (500, 0)}
            )
            fbe.setupHorizontalHeader()
            fbe.setupNameTable({"familyName": "T", "styleName": "Regular"})
            fbe.setupOS2()
            fbe.setupPost()
            fbe.font.save(extra_path)

            with merge_ttfonts(str(base_path), str(extra_path)) as merged:
                self.assertEqual(
                    [c.glyphName for c in merged["glyf"]["parent"].components],
                    ["shared.extra"],
                )

    def test_alias_beyond_format_zero_survives_serialization(self) -> None:
        with load_font(CFF_FIXTURE) as font:
            zero = font["cmap"].getBestCmap()[0x30]
            font["cmap"].tables = [buildCmapSubTable({0x30: zero}, 0, 0, 0)]
            alias_codepoints(font, {0x4E00: 0x30})
            output = BytesIO()
            font.save(output)
        with TTFont(output) as reloaded:
            cmap = reloaded.getBestCmap() or {}
            self.assertEqual(cmap[0x4E00], cmap[0x30])

    def test_alias_codepoints_refreshes_os2_ranges(self) -> None:
        with load_font(CFF_FIXTURE) as font:
            alias_codepoints(font, {0x10000: 0x0030})
            self.assertIn(57, font["OS/2"].getUnicodeRanges())
            output = BytesIO()
            font.save(output)
        with TTFont(BytesIO(output.getvalue())) as reloaded:
            self.assertEqual(reloaded["OS/2"].usLastCharIndex, 0xFFFF)
