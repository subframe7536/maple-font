from __future__ import annotations

import re
import unittest
from io import BytesIO
from pathlib import Path

import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

from scripts.feature.compiler import generate_fea_string_cn_only
from scripts.font_ops.fonttools import TTFont

SOURCES = Path(__file__).resolve().parents[2] / "sources"
CJK_BASE = SOURCES / "cjk/variable-source/MapleMono-CJK-Base-VF.ttf"


class Cv95WidthTest(unittest.TestCase):
    def test_circled_digits_use_full_width_only_when_cv95_is_enabled(self) -> None:
        codepoints = (0x278A, 0x2792, 0x2793, 0x2460)
        feature_sources = {
            "generated": generate_fea_string_cn_only(),
            **{
                name: (SOURCES / "features" / f"{name}.fea").read_text(encoding="utf-8")
                for name in ("cn", "regular_cn", "italic_cn")
            },
        }
        for name, source in feature_sources.items():
            with self.subTest(source=name), TTFont(CJK_BASE) as font:
                match = re.search(r"(?ms)^feature cv95 \{.*?^\} cv95;", source)
                self.assertIsNotNone(match)
                assert match is not None
                addOpenTypeFeaturesFromString(font, match.group())
                data = BytesIO()
                font.save(data)
                hb_font = hb.Font(hb.Face(data.getvalue()))
                for codepoint in codepoints:
                    for enabled in (False, True):
                        with self.subTest(codepoint=hex(codepoint), enabled=enabled):
                            buffer = hb.Buffer()
                            buffer.add_str(chr(codepoint))
                            buffer.guess_segment_properties()
                            hb.shape(hb_font, buffer, {"cv95": enabled})
                            glyph_id = buffer.glyph_infos[0].codepoint
                            suffix = ".full" if enabled else ""
                            self.assertEqual(
                                hb_font.get_glyph_name(glyph_id),
                                f"uni{codepoint:04X}{suffix}",
                            )
                            self.assertEqual(
                                buffer.glyph_positions[0].x_advance,
                                1200 if enabled else 600,
                            )
