from __future__ import annotations

from typing import TYPE_CHECKING, cast

from fontTools.fontBuilder import buildCmapSubTable

from scripts.font_ops.fonttools import TTFont, load_font, remove_overlaps
from scripts.font_ops.transform.glyph import _clear_glyph_program
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Iterable

    from scripts.font_ops.fonttools import MetricsTable


def compatible_hint_programs(base: TTFont, extra: TTFont) -> bool:
    """Glyph instructions reference font-wide functions and CVT indices."""
    return all(
        (tag in base) == (tag in extra)
        and (tag not in base or base.getTableData(tag) == extra.getTableData(tag))
        for tag in ("fpgm", "cvt ", "prep")
    )


def check_component_references(base: TTFont, extra: TTFont, added: list[str]) -> None:
    """Report components that would silently bind to different outlines."""
    shared = set(base.getGlyphOrder()).intersection(extra.getGlyphOrder())
    checked: set[str] = set()
    for name in added:
        glyph = extra["glyf"][name]
        if not glyph.isComposite():
            continue
        for component in glyph.components:
            target = component.glyphName
            if target not in shared or target in checked:
                continue
            checked.add(target)
            if base["glyf"][target].getCoordinates(base["glyf"]) != extra["glyf"][
                target
            ].getCoordinates(extra["glyf"]):
                logger.warning(
                    "Composite %s uses a different base outline for shared component %s",
                    name,
                    target,
                )


def _supports_codepoint(table_format: int, codepoint: int) -> bool:
    if table_format == 0:
        return codepoint <= 0xFF
    if table_format in (2, 4, 6):
        return codepoint <= 0xFFFF
    if table_format in (10, 12, 13):
        return codepoint <= 0x10FFFF
    return codepoint <= 0xFFFF


def merge_cmap_entries(
    base_font: TTFont,
    extra_font: TTFont,
    glyph_names: Iterable[str],
) -> set[int]:
    """Merge new Unicode mappings, adding a full cmap when needed."""
    allowed_glyphs = set(glyph_names)
    base_cmap = base_font["cmap"].getBestCmap() or {}
    entries = {
        codepoint: glyph_name
        for codepoint, glyph_name in (extra_font["cmap"].getBestCmap() or {}).items()
        if glyph_name in allowed_glyphs and codepoint not in base_cmap
    }

    skipped = [
        cp
        for cp, name in (extra_font["cmap"].getBestCmap() or {}).items()
        if cp not in base_cmap and name not in allowed_glyphs
    ]
    if skipped:
        logger.warning(
            "Skipped %d new codepoints with conflicting glyph names (first: U+%04X)",
            len(skipped),
            skipped[0],
        )

    tables = base_font["cmap"].tables
    if any(codepoint > 0xFFFF for codepoint in entries) and not any(
        table.isUnicode() and _supports_codepoint(table.format, 0x10000)
        for table in tables
    ):
        # The new full cmap takes precedence, so retain fallback-only BMP mappings.
        full_cmap = base_cmap.copy()
        for table in tables:
            if (
                not table.isUnicode()
                or table.isSymbol()
                or table.format not in (0, 2, 4, 6)
            ):
                continue
            for codepoint, glyph_name in table.cmap.items():
                full_cmap.setdefault(codepoint, glyph_name)
        entries = {
            codepoint: glyph_name
            for codepoint, glyph_name in entries.items()
            if codepoint not in full_cmap
        }
        tables.append(buildCmapSubTable(full_cmap, 12, 3, 10))

    merged_codepoints: set[int] = set()
    for table in tables:
        if not table.isUnicode() or table.isSymbol() or table.format == 14:
            continue
        supported_entries = {
            codepoint: glyph_name
            for codepoint, glyph_name in entries.items()
            if _supports_codepoint(table.format, codepoint)
        }
        table.cmap.update(supported_entries)
        merged_codepoints.update(supported_entries)
    return merged_codepoints


def merge_ttfonts(
    base_font_path: str,
    extra_font_path: str,
    *,
    remove_extra_overlaps: bool = False,
) -> TTFont:
    """Merge glyphs missing from the base, optionally simplifying extra outlines."""
    base_font: TTFont | None = None
    extra_font: TTFont | None = None
    try:
        base_font = load_font(base_font_path)
        extra_font = load_font(extra_font_path)
        if "head" in base_font and "head" in extra_font:
            base_upem = base_font.table("head").unitsPerEm
            extra_upem = extra_font.table("head").unitsPerEm
            if base_upem != extra_upem:
                raise ValueError(
                    f"Cannot merge fonts with mismatched unitsPerEm: "
                    f"base={base_upem}, extra={extra_upem}"
                )
        if "glyf" not in base_font or "glyf" not in extra_font:
            raise ValueError("merge_ttfonts requires glyf tables in both fonts")
        base_glyf = base_font["glyf"]
        extra_glyf = extra_font["glyf"]
        base_glyph_order = base_font.getGlyphOrder()
        extra_glyph_order = extra_font.getGlyphOrder()
        base_hmtx = cast("MetricsTable | None", base_font.get("hmtx", None))
        extra_hmtx = cast("MetricsTable | None", extra_font.get("hmtx", None))
        base_glyph_names = set(base_glyph_order)
        glyphs_to_add = [
            glyph_name
            for glyph_name in extra_glyph_order
            if glyph_name not in base_glyph_names
        ]

        if remove_extra_overlaps and glyphs_to_add:
            remove_overlaps(extra_font, glyphs_to_add)

        strip_foreign_hints = not compatible_hint_programs(base_font, extra_font)
        check_component_references(base_font, extra_font, glyphs_to_add)
        for glyph_name in glyphs_to_add:
            glyph = extra_glyf.glyphs[glyph_name]
            if strip_foreign_hints:
                _clear_glyph_program(glyph)
            base_glyf.glyphs[glyph_name] = glyph
            if base_hmtx and extra_hmtx and glyph_name in extra_hmtx.metrics:
                base_hmtx.metrics[glyph_name] = extra_hmtx.metrics[glyph_name]
            elif base_hmtx:
                base_hmtx.metrics[glyph_name] = (0, 0)

        updated_glyph_order = base_glyph_order + glyphs_to_add
        base_font.setGlyphOrder(updated_glyph_order)
        base_font["maxp"].numGlyphs = len(updated_glyph_order)

        if "cmap" in extra_font and "cmap" in base_font:
            merge_cmap_entries(base_font, extra_font, glyphs_to_add)

        if "hhea" in base_font:
            if base_hmtx:
                base_font.table("hhea").numberOfHMetrics = len(base_hmtx.metrics)
            base_font.table("hhea").recalc(base_font)
        return base_font
    except Exception:
        if base_font is not None:
            base_font.close()
        raise
    finally:
        if extra_font is not None:
            extra_font.close()
