from __future__ import annotations

from typing import TYPE_CHECKING

from fontTools.fontBuilder import buildCmapSubTable

from scripts.font_ops.subset import SubsetConfig, subset_to_glyphs

if TYPE_CHECKING:
    from scripts.font_ops.fonttools import TTFont


def remove_target_glyph(font: TTFont, glyph_name_suffix: str) -> None:
    """Subset out glyphs with the given suffix without stripping retained hints."""
    glyph_order = font.getGlyphOrder()
    keep_glyphs = [
        glyph_name
        for glyph_name in glyph_order
        if not glyph_name.endswith(glyph_name_suffix)
    ]
    if len(keep_glyphs) == len(glyph_order):
        return

    subset_to_glyphs(
        font,
        keep_glyphs,
        options=SubsetConfig(
            # Keep post glyph names; later native round-trips match tables by name.
            glyph_names=True,
            hinting=True,
            layout_features=("*",),
            name_ids=("*",),
            name_legacy=True,
            name_languages=("*",),
            notdef_outline=True,
        ),
    )


_CMAP_FORMAT_LIMITS = {
    0: 0xFF,
    2: 0xFFFF,
    4: 0xFFFF,
    6: 0xFFFF,
    10: 0x10FFFF,
    12: 0x10FFFF,
    13: 0x10FFFF,
}


def needs_full_cmap(font: TTFont, entries: dict[int, str]) -> bool:
    """Format 0 limits both codepoints and glyph IDs to one byte."""
    capacity = max(
        (
            _CMAP_FORMAT_LIMITS.get(getattr(t, "format", -1), -1)
            for t in font["cmap"].tables
            if getattr(t, "isUnicode", lambda: False)()
            and not getattr(t, "isSymbol", lambda: True)()
        ),
        default=-1,
    )
    return any(
        cp > capacity or (capacity == 0xFF and font.getGlyphID(name) > 0xFF)
        for cp, name in entries.items()
    )


def alias_codepoints(
    font: TTFont,
    code_mapping: dict[int, int] | None = None,
) -> None:
    if code_mapping is None:
        return

    best_cmap = font["cmap"].getBestCmap() or {}
    dst_glyphs: dict[int, str] = {
        source: best_cmap[destination]
        for source, destination in code_mapping.items()
        if destination in best_cmap
    }
    if not dst_glyphs:
        return

    tables = font["cmap"].tables
    if needs_full_cmap(font, dst_glyphs):
        tables.append(buildCmapSubTable(dict(best_cmap), 12, 3, 10))

    for table in tables:
        if not table.isUnicode() or table.isSymbol() or table.format == 14:
            continue
        if table.format in (2, 4, 6):
            supported = {cp: g for cp, g in dst_glyphs.items() if cp <= 0xFFFF}
        elif table.format == 0:
            supported = {
                cp: g
                for cp, g in dst_glyphs.items()
                if cp <= 0xFF and font.getGlyphID(g) <= 0xFF
            }
        else:
            supported = dst_glyphs
        table.cmap.update(supported)

    if "OS/2" in font:
        os2 = font.table("OS/2")
        os2.recalcUnicodeRanges(font)
        if os2.version >= 1:
            os2.recalcCodePageRanges(font)
