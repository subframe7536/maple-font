from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from fontTools.fontBuilder import buildCmapSubTable

from scripts.font_ops.fonttools import TTFont, load_font, remove_overlaps
from scripts.font_ops.transform.cjk import decompose_glyf_composite
from scripts.font_ops.transform.glyph import clear_glyph_program
from scripts.utils.logging import logger
from scripts.utils.native import load_native_module

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from scripts.font_ops.fonttools import MetricsTable


def compatible_hint_programs(base: TTFont, extra: TTFont) -> bool:
    """Glyph instructions reference font-wide functions and CVT indices."""
    return all(
        (tag in base) == (tag in extra)
        and (tag not in base or base.getTableData(tag) == extra.getTableData(tag))
        for tag in ("fpgm", "cvt ", "prep")
    )


def allocate_disambiguated_name(name: str, used: set[str]) -> str:
    candidate = f"{name}.extra"
    index = 1
    while candidate in used:
        candidate = f"{name}.extra{index}"
        index += 1
    return candidate


def resolve_glyph_additions(
    base_font: TTFont,
    extra_font: TTFont,
) -> tuple[list[str], dict[str, str]]:
    """Select glyphs to import from extra, disambiguating colliding new codepoints."""
    base_glyph_order = base_font.getGlyphOrder()
    extra_glyph_order = extra_font.getGlyphOrder()
    base_glyph_names = set(base_glyph_order)
    used_names = set(base_glyph_names) | set(extra_glyph_order)

    glyphs_to_add = [
        glyph_name
        for glyph_name in extra_glyph_order
        if glyph_name not in base_glyph_names
    ]
    rename_map: dict[str, str] = {}
    if "cmap" in base_font and "cmap" in extra_font:
        base_cmap = base_font["cmap"].getBestCmap() or {}
        extra_cmap = extra_font["cmap"].getBestCmap() or {}
        for codepoint, glyph_name in sorted(extra_cmap.items()):
            if (
                codepoint not in base_cmap
                and glyph_name in base_glyph_names
                and glyph_name not in rename_map
            ):
                new_name = allocate_disambiguated_name(glyph_name, used_names)
                used_names.add(new_name)
                rename_map[glyph_name] = new_name
                glyphs_to_add.append(new_name)
    return glyphs_to_add, rename_map


def check_component_references(
    base: TTFont,
    extra: TTFont,
    added: list[str],
    *,
    decompose: bool = False,
) -> list[str]:
    """Report (and optionally decompose) components that would bind to different outlines."""
    shared = set(base.getGlyphOrder()).intersection(extra.getGlyphOrder())
    checked: dict[str, bool] = {}
    conflicting: list[str] = []
    for name in added:
        if name not in extra["glyf"]:
            continue
        glyph = extra["glyf"][name]
        if not glyph.isComposite():
            continue
        has_conflict = False
        for component in glyph.components:
            target = component.glyphName
            if target not in shared:
                continue
            if target not in checked:
                checked[target] = base["glyf"][target].getCoordinates(
                    base["glyf"]
                ) != extra["glyf"][target].getCoordinates(extra["glyf"])
            if checked[target]:
                logger.warning(
                    "Composite %s uses a different base outline for shared component %s",
                    name,
                    target,
                )
                has_conflict = True
        if has_conflict:
            conflicting.append(name)

    if decompose and conflicting:
        extra_glyf = extra["glyf"]
        for name in conflicting:
            decomposed = decompose_glyf_composite(extra_glyf, name)
            decomposed.recalcBounds(extra_glyf)
            extra_glyf.glyphs[name] = decomposed
            logger.info(
                "Decomposed conflicting composite glyph %s before merging",
                name,
            )
    return conflicting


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
    *,
    glyph_rename_map: dict[str, str] | None = None,
) -> set[int]:
    """Merge new Unicode mappings, adding a full cmap when needed."""
    allowed_glyphs = set(glyph_names)
    rename = glyph_rename_map or {}
    base_cmap = base_font["cmap"].getBestCmap() or {}
    entries: dict[int, str] = {}
    skipped: list[int] = []
    for codepoint, glyph_name in (extra_font["cmap"].getBestCmap() or {}).items():
        if codepoint in base_cmap:
            continue
        target_name = rename.get(glyph_name, glyph_name)
        if target_name in allowed_glyphs:
            entries[codepoint] = target_name
        else:
            skipped.append(codepoint)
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
            and (table.format != 0 or base_font.getGlyphID(glyph_name) <= 0xFF)
        }
        table.cmap.update(supported_entries)
        merged_codepoints.update(supported_entries)
    return merged_codepoints


def _try_native_merge_ttfonts(
    base_font_path: str,
    extra_font_path: str,
    *,
    remove_extra_overlaps: bool,
    transform_config: Mapping[str, Any] | None = None,
) -> tuple[TTFont, bool] | None:
    native = load_native_module(allow_download=False)
    if native is None:
        return None
    if hasattr(native, "merge_ttfonts_files"):
        transform_json = (
            json.dumps(transform_config) if transform_config is not None else None
        )
        merged_bytes, _, _ = native.merge_ttfonts_files(
            base_font_path,
            extra_font_path,
            remove_extra_overlaps,
            transform_json,
            None,
        )
        return (
            TTFont(BytesIO(merged_bytes), recalcTimestamp=False),
            transform_config is not None,
        )
    if not hasattr(native, "merge_ttfonts"):
        return None
    base_bytes = Path(base_font_path).read_bytes()
    extra_bytes = Path(extra_font_path).read_bytes()
    merged_bytes, _, _ = native.merge_ttfonts(
        base_bytes, extra_bytes, remove_extra_overlaps
    )
    return TTFont(BytesIO(merged_bytes), recalcTimestamp=False), False


def merge_ttfonts_with_transform(
    base_font_path: str,
    extra_font_path: str,
    *,
    remove_extra_overlaps: bool = False,
    transform_config: Mapping[str, Any] | None = None,
) -> tuple[TTFont, bool]:
    """Merge glyphs missing from the base, fusing ``transform_config`` in Rust when supported.

    Returns ``(merged_font, transform_applied)`` so callers only run the separate
    Python/native width-transform pass when ``transform_applied`` is ``False``.
    """
    native_merged = _try_native_merge_ttfonts(
        base_font_path,
        extra_font_path,
        remove_extra_overlaps=remove_extra_overlaps,
        transform_config=transform_config,
    )
    if native_merged is not None:
        return native_merged
    return (
        _merge_ttfonts_python(
            base_font_path,
            extra_font_path,
            remove_extra_overlaps=remove_extra_overlaps,
        ),
        False,
    )


def merge_ttfonts(
    base_font_path: str,
    extra_font_path: str,
    *,
    remove_extra_overlaps: bool = False,
) -> TTFont:
    """Merge glyphs missing from the base, optionally simplifying extra outlines."""
    merged, _ = merge_ttfonts_with_transform(
        base_font_path,
        extra_font_path,
        remove_extra_overlaps=remove_extra_overlaps,
        transform_config=None,
    )
    return merged


def _merge_ttfonts_python(
    base_font_path: str,
    extra_font_path: str,
    *,
    remove_extra_overlaps: bool = False,
) -> TTFont:

    base_font: TTFont | None = None
    extra_font: TTFont | None = None
    try:
        base_font = load_font(base_font_path)
        extra_font = load_font(extra_font_path)
        for role, font in (("base", base_font), ("extra", extra_font)):
            if "fvar" in font or "gvar" in font:
                raise ValueError(
                    f"merge_ttfonts requires static inputs; {role} is variable. "
                    "Use merge_vf or merge_masters_into_vf, or instantiate a static font first."
                )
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
        base_hmtx = cast("MetricsTable | None", base_font.get("hmtx", None))
        extra_hmtx = cast("MetricsTable | None", extra_font.get("hmtx", None))
        glyphs_to_add, rename_map = resolve_glyph_additions(base_font, extra_font)
        if glyphs_to_add and "vmtx" in base_font:
            raise ValueError(
                "cannot add glyphs to a base font with vmtx: vertical metrics are not merged"
            )
        reverse_rename = {target: source for source, target in rename_map.items()}
        source_glyphs = [reverse_rename.get(name, name) for name in glyphs_to_add]

        if remove_extra_overlaps and source_glyphs:
            remove_overlaps(extra_font, source_glyphs)

        strip_foreign_hints = not compatible_hint_programs(base_font, extra_font)
        check_component_references(base_font, extra_font, source_glyphs, decompose=True)
        updated_glyph_order = base_glyph_order + glyphs_to_add
        updated_glyph_names = set(updated_glyph_order)
        for dest_name, source_name in zip(glyphs_to_add, source_glyphs, strict=True):
            glyph = extra_glyf.glyphs[source_name]
            if strip_foreign_hints:
                clear_glyph_program(glyph)
            if glyph.isComposite():
                for component in glyph.components:
                    target_name = rename_map.get(
                        component.glyphName, component.glyphName
                    )
                    if target_name not in updated_glyph_names:
                        raise ValueError(f"missing component for {source_name}")
                    component.glyphName = target_name
            base_glyf.glyphs[dest_name] = glyph
            if base_hmtx and extra_hmtx and source_name in extra_hmtx.metrics:
                base_hmtx.metrics[dest_name] = extra_hmtx.metrics[source_name]
            elif base_hmtx:
                base_hmtx.metrics[dest_name] = (0, 0)

        base_font.setGlyphOrder(updated_glyph_order)
        base_font["maxp"].numGlyphs = len(updated_glyph_order)

        if "cmap" in extra_font and "cmap" in base_font:
            merge_cmap_entries(
                base_font,
                extra_font,
                glyphs_to_add,
                glyph_rename_map=rename_map,
            )

        if "hhea" in base_font:
            if base_hmtx:
                base_font.table("hhea").numberOfHMetrics = len(base_hmtx.metrics)
            base_font.table("hhea").recalc(base_font)
        if "OS/2" in base_font:
            os2 = base_font.table("OS/2")
            os2.recalcUnicodeRanges(base_font)
            if os2.version >= 1:
                os2.recalcCodePageRanges(base_font)
        return base_font
    except Exception:
        if base_font is not None:
            base_font.close()
        raise
    finally:
        if extra_font is not None:
            extra_font.close()
