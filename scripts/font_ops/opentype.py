from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from scripts.font_ops.fonttools import TTFont


def remove_target_glyph(font: TTFont, glyph_name_suffix: str) -> None:
    """Subset out glyphs with the given suffix without stripping retained hints."""
    from scripts.font_ops.subset import SubsetConfig, subset_to_glyphs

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
            hinting=True,
            layout_features=("*",),
            name_ids=("*",),
            name_legacy=True,
            name_languages=("*",),
            notdef_outline=True,
        ),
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
    if any(cp > 0xFFFF for cp in dst_glyphs) and not any(
        t.isUnicode() and not t.isSymbol() and t.format in (10, 12, 13) for t in tables
    ):
        from fontTools.fontBuilder import buildCmapSubTable

        tables.append(buildCmapSubTable(dict(best_cmap), 12, 3, 10))

    for table in tables:
        if not table.isUnicode() or table.isSymbol() or table.format == 14:
            continue
        if table.format in (2, 4, 6):
            supported = {cp: g for cp, g in dst_glyphs.items() if cp <= 0xFFFF}
        elif table.format == 0:
            supported = {cp: g for cp, g in dst_glyphs.items() if cp <= 0xFF}
        else:
            supported = dst_glyphs
        table.cmap.update(supported)
