from __future__ import annotations

import unittest
from io import BytesIO
from typing import cast

from fontTools.fontBuilder import FontBuilder, buildCmapSubTable
from fontTools.pens.ttGlyphPen import TTGlyphPen

from scripts.font_ops.fonttools import TTFont
from scripts.font_ops.merge import merge_cmap_entries


def build_cmap_font(cmap: dict[int, str]) -> TTFont:
    glyph_order = [".notdef", *dict.fromkeys(cmap.values())]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap(cmap)
    builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in glyph_order})
    builder.setupHorizontalMetrics(dict.fromkeys(glyph_order, (600, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.setupMaxp()
    return cast("TTFont", builder.font)


class FontOpsCmapTest(unittest.TestCase):
    def test_merge_respects_subtable_ranges_and_existing_mappings(self) -> None:
        base = build_cmap_font({0x41: "existing", 0x10001: "existing-supp"})
        extra = build_cmap_font(
            {
                0x41: "replacement",
                0x42: "new-bmp",
                0x10000: "new-supp",
            }
        )

        merged = merge_cmap_entries(
            base,
            extra,
            {"replacement", "new-bmp", "new-supp"},
        )

        self.assertEqual(merged, {0x42, 0x10000})
        self.assertEqual((base["cmap"].getBestCmap() or {})[0x41], "existing")
        format_4 = next(table for table in base["cmap"].tables if table.format == 4)
        format_12 = next(table for table in base["cmap"].tables if table.format == 12)
        self.assertEqual(format_4.cmap[0x42], "new-bmp")
        self.assertNotIn(0x10000, format_4.cmap)
        self.assertEqual(format_12.cmap[0x10000], "new-supp")

    def test_new_format_12_preserves_mappings_from_all_unicode_bmp_tables(self) -> None:
        preferred = {0x41: "preferred"}
        fallback = {0x41: "alternate", 0x42: "fallback", 0x43: "protected"}
        symbol = {0xF041: "symbol"}
        incoming = {0x43: "replacement", 0x44: "new-bmp", 0x20021: "new-supp"}
        glyph_names = (
            *preferred.values(),
            *fallback.values(),
            *symbol.values(),
            *incoming.values(),
        )
        base = build_cmap_font(dict(enumerate(glyph_names, start=0x41)))
        base["cmap"].tables = [
            buildCmapSubTable(fallback.copy(), 4, 0, 3),
            buildCmapSubTable(symbol.copy(), 4, 3, 0),
            buildCmapSubTable(preferred.copy(), 4, 3, 1),
        ]
        extra = build_cmap_font(incoming)

        merged = merge_cmap_entries(base, extra, incoming.values())

        with BytesIO() as output:
            base.save(output)
            output.seek(0)
            with TTFont(output) as final:
                self.assertEqual(
                    final.getBestCmap(),
                    fallback | preferred | {0x44: "new-bmp", 0x20021: "new-supp"},
                )
                unicode_bmp = final["cmap"].getcmap(0, 3)
                windows_bmp = final["cmap"].getcmap(3, 1)
                assert unicode_bmp is not None and windows_bmp is not None
                self.assertEqual(unicode_bmp.cmap, fallback | {0x44: "new-bmp"})
                self.assertEqual(windows_bmp.cmap, preferred | {0x44: "new-bmp"})
        self.assertEqual(merged, {0x44, 0x20021})


if __name__ == "__main__":
    unittest.main()
