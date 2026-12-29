#!/usr/bin/env python3
from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.otTables import VarIdxMap
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.instancer import otRound
from fontTools.varLib.iup import iup_delta

from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.font_ops.merge import (
    allocate_disambiguated_name,
    check_component_references,
    compatible_hint_programs,
    merge_cmap_entries,
    resolve_glyph_additions,
)
from scripts.font_ops.transform.cjk import decompose_glyf_composite
from scripts.font_ops.transform.glyph import clear_glyph_program
from scripts.utils.logging import logger
from scripts.utils.native import load_native_module

if TYPE_CHECKING:
    from collections.abc import Iterable
    from numbers import Real

FontInput = str | Path | TTFont

WEIGHT_AXIS_TAG = "wght"
MIN_WEIGHT_SUPPORT = (-1.0, -1.0, 0.0)
MAX_WEIGHT_SUPPORT = (0.0, 1.0, 1.0)
CORE_GLYF_TABLES = ("glyf", "hmtx")
VARIABLE_GLYF_TABLES = (*CORE_GLYF_TABLES, "gvar")
_OFFSET_SCALING_FLAGS = 0x0800 | 0x1000


def drop_font_tables(font: TTFont, table_tags: Iterable[str]) -> bool:
    """Drop tables if they exist."""
    changed = False
    for table_tag in table_tags:
        if table_tag in font:
            del font[table_tag]
            changed = True
    return changed


def _check_metric_variations(font: TTFont, role: str) -> None:
    # Appended glyphs can alias the last delta in a glyph-indexed metric map.
    for tag in ("HVAR", "VVAR"):
        if tag not in font:
            continue
        store = font[tag].table.VarStore
        if store is None or store.Format != 1:
            raise ValueError(f"{role} has an unsupported {tag} variation store")
        if any(any(row) for data in store.VarData for row in data.Item):
            raise ValueError(
                f"cannot merge new glyphs: {role} contains nonzero {tag} deltas"
            )
        if "gvar" not in font:
            continue
        axis, a, b = (0, -4, -3) if tag == "HVAR" else (1, -2, -1)
        for tuples in font["gvar"].variations.values():
            for variation in tuples:
                coords = variation.coordinates
                if (coords[a] or (0, 0))[axis] != (coords[b] or (0, 0))[axis]:
                    raise ValueError(
                        f"cannot merge new glyphs: {role} {tag} masks a nonzero gvar advance"
                    )


def _check_base_merge_metrics(base: TTFont) -> None:
    _check_metric_variations(base, "base font")
    if "vmtx" in base:
        raise ValueError(
            "cannot add glyphs to a base font with vmtx: vertical metrics are not merged"
        )


def _font_input_to_bytes(font_input: FontInput) -> bytes:
    if isinstance(font_input, TTFont):
        buf = BytesIO()
        font_input.save(buf)
        return buf.getvalue()
    return Path(font_input).read_bytes()


def _try_native_merge_vf(
    base_font: FontInput,
    extra_font: FontInput,
    *,
    align_cjk_wght_axis: bool = False,
) -> tuple[TTFont, list[str], int] | None:
    native = load_native_module(allow_download=False)
    if native is None:
        return None
    if (
        isinstance(base_font, (str, Path))
        and isinstance(extra_font, (str, Path))
        and hasattr(native, "merge_vf_files")
    ):
        merged_bytes, added_glyphs, added_codepoints = native.merge_vf_files(
            str(base_font),
            str(extra_font),
            None,
            align_cjk_wght_axis,
        )
        return (
            TTFont(BytesIO(merged_bytes), recalcTimestamp=False),
            added_glyphs,
            added_codepoints,
        )
    if align_cjk_wght_axis or not hasattr(native, "merge_vf"):
        return None
    base_bytes = _font_input_to_bytes(base_font)
    extra_bytes = _font_input_to_bytes(extra_font)
    merged_bytes, added_glyphs, added_codepoints = native.merge_vf(
        base_bytes, extra_bytes
    )
    return (
        TTFont(BytesIO(merged_bytes), recalcTimestamp=False),
        added_glyphs,
        added_codepoints,
    )


def merge_vf(
    base_font: FontInput,
    extra_font: FontInput,
    *,
    align_cjk_wght_axis: bool = False,
) -> tuple[TTFont, list[str], int]:
    native_result = _try_native_merge_vf(
        base_font,
        extra_font,
        align_cjk_wght_axis=align_cjk_wght_axis,
    )
    if native_result is not None:
        return native_result

    base: TTFont
    if isinstance(base_font, TTFont):
        base, should_close_base = base_font, False
    else:
        base, should_close_base = load_font(base_font, decompile=True), True
    extra: TTFont
    if isinstance(extra_font, TTFont):
        extra, should_close_extra = extra_font, False
    else:
        extra, should_close_extra = load_font(extra_font, decompile=True), True

    try:
        if align_cjk_wght_axis:
            _align_cjk_wght_axis(base, extra)
        _validate_merge_inputs(base, extra)
        added_glyphs, rename_map = _merge_glyph_tables(base, extra)
        if not added_glyphs:
            return base, [], 0
        added_codepoints = len(
            merge_cmap_entries(
                base,
                extra,
                added_glyphs,
                glyph_rename_map=rename_map,
            )
        )
        recalculate_font_metrics(base)
        # Glyph-order dependent variation maps become stale after merge.
        drop_font_tables(base, ("HVAR", "VVAR"))

        return base, added_glyphs, added_codepoints
    except Exception:
        if should_close_base:
            base.close()
        raise
    finally:
        if should_close_extra:
            extra.close()


def weight_axis(font: TTFont):
    if "fvar" not in font:
        return None
    return next((axis for axis in font["fvar"].axes if axis.axisTag == "wght"), None)


def get_unicode_cmap(font: TTFont) -> dict[int, str]:
    """Extract unicode cmap entries from font."""
    result: dict[int, str] = {}
    for table in font["cmap"].tables:
        if table.isUnicode():
            result.update(table.cmap)
    return result


def get_cmap_codepoints(font: TTFont) -> set[int]:
    """Extract all unicode codepoints from font."""
    return set(get_unicode_cmap(font))


def rebuild_weight_masters_with_regular_default(
    font: TTFont,
    min_master: TTFont,
    regular_master: TTFont,
    max_master: TTFont | None = None,
    axis_tag: str = "wght",
) -> None:
    """Replace weight masters with Regular as default and min/max deltas."""
    _require_tables(font, VARIABLE_GLYF_TABLES, "Font")
    _require_tables(min_master, CORE_GLYF_TABLES, "Min master")
    _require_tables(regular_master, CORE_GLYF_TABLES, "Regular master")
    if max_master is not None:
        _require_tables(max_master, CORE_GLYF_TABLES, "Max master")

    glyf = font.table("glyf")
    h_metrics = font.table("hmtx").metrics
    v_metrics = font.table("vmtx").metrics if "vmtx" in font else None
    variations: dict[str, list[TupleVariation]] = {}

    for glyph_name in font.getGlyphOrder():
        min_coords = _glyph_coordinates(min_master, glyph_name)
        reg_coords = _glyph_coordinates(regular_master, glyph_name)
        max_coords = (
            _glyph_coordinates(max_master, glyph_name)
            if max_master
            else _interpolated_coordinates(font, glyph_name, axis_tag, 1.0)
        )

        glyf._setCoordinates(glyph_name, reg_coords, h_metrics, v_metrics)

        variations[glyph_name] = _build_weight_variations(
            reg_coords, min_coords, max_coords, glyph_name, axis_tag
        )

    font["gvar"].variations = variations

    # The three masters use the original axis endpoints and default.
    # Keep the nonlinear mapping used by the corresponding Latin font.
    drop_font_tables(font, ("HVAR", "MVAR"))


def _try_native_merge_masters_into_vf(
    base: TTFont,
    min_master: TTFont,
    regular_master: TTFont,
    max_master: TTFont,
    axis_tag: str,
) -> tuple[list[str], int] | None:
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(native, "merge_masters_into_vf"):
        return None
    merged_bytes, added_glyphs, added_codepoints = native.merge_masters_into_vf(
        _font_input_to_bytes(base),
        _font_input_to_bytes(min_master),
        _font_input_to_bytes(regular_master),
        _font_input_to_bytes(max_master),
        axis_tag,
    )
    with TTFont(BytesIO(merged_bytes), recalcTimestamp=False) as merged:
        base.setGlyphOrder(merged.getGlyphOrder())
        for tag in ("glyf", "loca", "hmtx", "gvar", "cmap", "maxp", "post"):
            if tag in merged:
                base[tag] = merged[tag]
        for tag in ("OS/2", "HVAR", "VVAR"):
            if tag in merged:
                base[tag] = merged[tag]
            elif tag in base:
                del base[tag]
    return added_glyphs, added_codepoints


def merge_masters_into_vf(
    base: TTFont,
    min_master: TTFont,
    regular_master: TTFont,
    max_master: TTFont,
    axis_tag: str = "wght",
) -> tuple[list[str], int]:
    """Merge static masters into a variable font as new glyphs with gvar deltas.

    For each glyph in *regular_master* not already in *base*:
    - Copy glyf / hmtx from the regular master.
    - Compute gvar deltas: min delta (-1 … 0) and max delta (0 … 1).
    - Update cmap with any new codepoints.

    Returns ``(added_glyph_names, added_codepoints)``.
    """
    native_result = _try_native_merge_masters_into_vf(
        base, min_master, regular_master, max_master, axis_tag
    )
    if native_result is not None:
        return native_result

    _require_tables(base, (*VARIABLE_GLYF_TABLES, "cmap", "maxp"), "Base font")
    _require_tables(min_master, CORE_GLYF_TABLES, "Min master")
    _require_tables(regular_master, (*CORE_GLYF_TABLES, "cmap"), "Regular master")
    _require_tables(max_master, CORE_GLYF_TABLES, "Max master")
    base_upem = base.table("head").unitsPerEm
    for label, master in (
        ("Min master", min_master),
        ("Regular master", regular_master),
        ("Max master", max_master),
    ):
        master_upem = master.table("head").unitsPerEm
        if master_upem != base_upem:
            raise ValueError(
                f"{label} unitsPerEm mismatch: base={base_upem}, master={master_upem}"
            )
    strip_foreign_hints = not compatible_hint_programs(base, regular_master)

    base_glyph_order = base.getGlyphOrder()
    glyphs_to_add, rename_map = resolve_glyph_additions(base, regular_master)
    if not glyphs_to_add:
        return [], 0
    _check_base_merge_metrics(base)
    for master, label in (
        (regular_master, "regular master"),
        (min_master, "min master"),
        (max_master, "max master"),
    ):
        if "fvar" in master or "gvar" in master:
            raise ValueError(f"{label} must be static; instantiate it or use merge_vf")
        _check_metric_variations(master, label)
    reverse_rename = {target: source for source, target in rename_map.items()}
    source_glyphs = [reverse_rename.get(name, name) for name in glyphs_to_add]

    base_glyf = base["glyf"]
    base_hmtx = base["hmtx"]
    base_gvar = base["gvar"]
    reg_glyf = regular_master["glyf"]
    reg_hmtx = regular_master["hmtx"]

    conflicting = check_component_references(
        base, regular_master, source_glyphs, decompose=False
    )
    decomposed_overrides: dict[int, dict[str, Any]] = {}
    if conflicting:
        for master in (regular_master, min_master, max_master):
            if id(master) in decomposed_overrides:
                continue
            master_glyf = master["glyf"]
            overrides: dict[str, Any] = {}
            for name in conflicting:
                if name in master_glyf and master_glyf[name].isComposite():
                    decomposed = decompose_glyf_composite(master_glyf, name)
                    decomposed.recalcBounds(master_glyf)
                    overrides[name] = decomposed
            if overrides:
                decomposed_overrides[id(master)] = overrides

    # Copy shared components privately so composites retain their own
    # master coordinates/variations instead of inheriting base's gvar deltas.
    used = (
        set(base_glyph_order) | set(regular_master.getGlyphOrder()) | set(glyphs_to_add)
    )
    shared = set(base_glyph_order)
    reg_overrides = decomposed_overrides.get(id(regular_master), {})
    for name in source_glyphs:
        glyph = reg_overrides.get(name, reg_glyf[name])
        if glyph.isComposite():
            for component in glyph.components:
                child = component.glyphName
                if child in shared and child not in rename_map:
                    private = allocate_disambiguated_name(child, used)
                    used.add(private)
                    rename_map[child] = private
                    source_glyphs.append(child)
                    glyphs_to_add.append(private)

    updated_glyph_names = set(base_glyph_order) | set(glyphs_to_add)
    min_glyf = min_master["glyf"]
    max_glyf = max_master["glyf"]
    min_overrides = decomposed_overrides.get(id(min_master), {})
    max_overrides = decomposed_overrides.get(id(max_master), {})

    for source_name in source_glyphs:
        reg_glyph = reg_overrides.get(source_name, reg_glyf[source_name])
        _validate_master_glyph(source_name, reg_glyph, min_glyf, min_overrides, "Min")
        _validate_master_glyph(source_name, reg_glyph, max_glyf, max_overrides, "Max")

    for dest_name, source_name in zip(glyphs_to_add, source_glyphs, strict=True):
        copied = deepcopy(reg_overrides.get(source_name, reg_glyf[source_name]))
        if strip_foreign_hints:
            clear_glyph_program(copied)
        if copied.isComposite():
            for component in copied.components:
                target_name = rename_map.get(component.glyphName, component.glyphName)
                if target_name not in updated_glyph_names:
                    raise ValueError(f"missing component for {source_name}")
                component.glyphName = target_name
        base_glyf.glyphs[dest_name] = copied
        base_hmtx.metrics[dest_name] = reg_hmtx.metrics.get(source_name, (0, 0))

        reg_coords = _glyph_coordinates_with_override(
            regular_master, source_name, reg_overrides
        )
        min_coords = _glyph_coordinates_with_override(
            min_master, source_name, min_overrides
        )
        max_coords = _glyph_coordinates_with_override(
            max_master, source_name, max_overrides
        )
        base_gvar.variations[dest_name] = _build_weight_variations(
            reg_coords, min_coords, max_coords, dest_name, axis_tag
        )

    _append_glyph_order(base, base_glyph_order, glyphs_to_add)

    added_codepoints = len(
        merge_cmap_entries(
            base,
            regular_master,
            glyphs_to_add,
            glyph_rename_map=rename_map,
        )
    )
    if added_codepoints and "OS/2" in base:
        _recalculate_os2_ranges(base)
    drop_font_tables(base, ("HVAR", "VVAR"))

    return glyphs_to_add, added_codepoints


def recalculate_font_metrics(font: TTFont) -> None:
    """Recalculate common horizontal and OS/2 metrics."""
    if "hhea" in font and "hmtx" in font:
        hhea = font.table("hhea")
        hhea.numberOfHMetrics = len(font.table("hmtx").metrics)
        hhea.recalc(font)

    if "OS/2" in font:
        font.table("OS/2").recalcAvgCharWidth(font)
        _recalculate_os2_ranges(font)


def _recalculate_os2_ranges(font: TTFont) -> None:
    os2 = font.table("OS/2")
    os2.recalcUnicodeRanges(font)
    if os2.version >= 1:
        os2.recalcCodePageRanges(font)


def _glyph_coordinates(font: TTFont, glyph_name: str) -> GlyphCoordinates:
    glyf = font.table("glyf")
    h_metrics = font.table("hmtx").metrics
    v_metrics = font.table("vmtx").metrics if "vmtx" in font else None
    result = glyf._getCoordinatesAndControls(glyph_name, h_metrics, v_metrics)
    if result is None:
        return GlyphCoordinates()
    coordinates, _ = result
    return coordinates


def _glyph_coordinates_with_override(
    font: TTFont, glyph_name: str, overrides: dict[str, Any]
) -> GlyphCoordinates:
    if glyph_name not in overrides:
        return _glyph_coordinates(font, glyph_name)
    glyf = font.table("glyf")
    original = glyf.glyphs.get(glyph_name)
    glyf.glyphs[glyph_name] = overrides[glyph_name]
    try:
        return _glyph_coordinates(font, glyph_name)
    finally:
        if original is None:
            glyf.glyphs.pop(glyph_name, None)
        else:
            glyf.glyphs[glyph_name] = original


def _component_placement_matches(a: Any, b: Any) -> bool:
    a_offset = hasattr(a, "x") and hasattr(a, "y")
    b_offset = hasattr(b, "x") and hasattr(b, "y")
    if a_offset and b_offset:
        return True
    if a_offset != b_offset:
        return False
    return getattr(a, "firstPt", None) == getattr(b, "firstPt", None) and getattr(
        a, "secondPt", None
    ) == getattr(b, "secondPt", None)


def _validate_master_glyph(
    glyph_name: str,
    regular: Any,
    master_glyf: Any,
    overrides: dict[str, Any],
    label: str,
) -> None:
    if glyph_name in overrides:
        other = overrides[glyph_name]
    elif glyph_name in master_glyf.glyphs:
        other = master_glyf[glyph_name]
    else:
        raise ValueError(f"{label} master missing glyph {glyph_name}")

    reg_contours = getattr(regular, "numberOfContours", 0)
    other_contours = getattr(other, "numberOfContours", 0)
    if reg_contours != other_contours:
        raise ValueError(f"{label} master has incompatible topology for {glyph_name}")

    if reg_contours > 0:
        if list(regular.endPtsOfContours) != list(other.endPtsOfContours):
            raise ValueError(
                f"{label} master has incompatible topology for {glyph_name}"
            )
        if [f & 1 for f in regular.flags] != [f & 1 for f in other.flags]:
            raise ValueError(
                f"{label} master has incompatible topology for {glyph_name}"
            )
        return

    if regular.isComposite() or other.isComposite():
        reg_comps = list(getattr(regular, "components", ()))
        other_comps = list(getattr(other, "components", ()))
        if len(reg_comps) != len(other_comps):
            raise ValueError(
                f"{label} master has incompatible topology for {glyph_name}"
            )
        for a, b in zip(other_comps, reg_comps, strict=True):
            if (
                a.glyphName != b.glyphName
                or getattr(a, "transform", None) != getattr(b, "transform", None)
                or ((a.flags ^ b.flags) & _OFFSET_SCALING_FLAGS) != 0
                or not _component_placement_matches(a, b)
            ):
                raise ValueError(
                    f"{label} master has incompatible topology for {glyph_name}"
                )


def variation_scalar(support: tuple[float, ...], normalized_position: float) -> float:
    """Return the scalar for one normalized variation support region."""
    min_s, peak, max_s = (
        (support[0], support[1], support[2])
        if len(support) == 3
        else (support[0], support[0], support[0])
    )
    if peak == 0:
        return 0.0
    if normalized_position == peak:
        return 1.0
    if normalized_position < peak:
        if normalized_position < min_s or peak == min_s:
            return 0.0
        return (normalized_position - min_s) / (peak - min_s)
    if normalized_position > max_s or max_s == peak:
        return 0.0
    return (max_s - normalized_position) / (max_s - peak)


def _interpolated_coordinates(
    font: TTFont, glyph_name: str, axis_tag: str, normalized_position: float
) -> GlyphCoordinates:
    coordinates = _glyph_coordinates(font, glyph_name)
    original = list(cast("Iterable[tuple[Real, Real]]", coordinates))
    glyf_table = font["glyf"]
    glyph = glyf_table[glyph_name]
    end_points = (
        list(glyph.endPtsOfContours)
        if getattr(glyph, "numberOfContours", 0) > 0
        else None
    )
    for variation in font["gvar"].variations.get(glyph_name, []):
        if not variation.axes or variation.coordinates is None:
            continue
        if axis_tag not in variation.axes:
            continue

        # Evaluate every axis in multi-axis tuples (other axes sit at default 0.0).
        scalar = 1.0
        for other_tag, other_support in variation.axes.items():
            pos = normalized_position if other_tag == axis_tag else 0.0
            scalar *= variation_scalar(other_support, pos)
            if scalar == 0.0:
                break
        if scalar == 0.0:
            continue

        deltas = list(variation.coordinates)
        if any(delta is None for delta in deltas) and end_points is not None:
            # IUP expects the original outline plus four phantom points.
            deltas = cast(
                "list[tuple[float, float] | None]",
                iup_delta(deltas, original, end_points),
            )

        for index, delta in enumerate(deltas):
            if delta is None:
                continue
            dx, dy = delta
            x, y = cast("tuple[float, float]", coordinates[index])
            coordinates[index] = (x + dx * scalar, y + dy * scalar)

    return coordinates


def _require_tables(font: TTFont, table_tags: Iterable[str], font_role: str) -> None:
    for table_tag in table_tags:
        if table_tag not in font:
            raise ValueError(f"{font_role} is missing required table: {table_tag}")


def _build_weight_variations(
    default_coordinates: GlyphCoordinates,
    min_coordinates: GlyphCoordinates,
    max_coordinates: GlyphCoordinates,
    glyph_name: str,
    axis_tag: str = WEIGHT_AXIS_TAG,
) -> list[TupleVariation]:
    variations: list[TupleVariation] = []

    if (
        len(default_coordinates) != len(max_coordinates)
        or len(default_coordinates) != len(min_coordinates)
        or len(min_coordinates) != len(max_coordinates)
    ):
        raise ValueError(
            f"Point count mismatch for {glyph_name}: "
            f"default={len(default_coordinates)}, min={len(min_coordinates)}, max={len(max_coordinates)}"
        )

    min_delta = [
        (otRound(to_x - from_x), otRound(to_y - from_y))
        for (from_x, from_y), (to_x, to_y) in zip(
            cast("Iterable[tuple[float, float]]", default_coordinates),
            cast("Iterable[tuple[float, float]]", min_coordinates),
            strict=False,
        )
    ]

    max_delta = [
        (otRound(to_x - from_x), otRound(to_y - from_y))
        for (from_x, from_y), (to_x, to_y) in zip(
            cast("Iterable[tuple[float, float]]", default_coordinates),
            cast("Iterable[tuple[float, float]]", max_coordinates),
            strict=False,
        )
    ]

    if any(dx or dy for dx, dy in min_delta):
        variations.append(TupleVariation({axis_tag: MIN_WEIGHT_SUPPORT}, min_delta))
    if any(dx or dy for dx, dy in max_delta):
        variations.append(TupleVariation({axis_tag: MAX_WEIGHT_SUPPORT}, max_delta))
    return variations


def merge_masters_into_vf_from_paths(
    base_path: str | Path,
    min_path: str | Path,
    regular_path: str | Path,
    max_path: str | Path,
    *,
    axis_tag: str = "wght",
    output_path: str | Path | None = None,
) -> tuple[TTFont | None, list[str], int]:
    """Merge static masters from file paths into a VF, avoiding Python decompile when native supports it."""
    native = load_native_module(allow_download=False)
    if native is not None and hasattr(native, "merge_masters_into_vf_files"):
        merged_bytes, added_glyphs, added_codepoints = (
            native.merge_masters_into_vf_files(
                str(base_path),
                str(min_path),
                str(regular_path),
                str(max_path),
                axis_tag,
                str(output_path) if output_path is not None else None,
            )
        )
        font = (
            TTFont(BytesIO(merged_bytes), recalcTimestamp=False)
            if merged_bytes is not None
            else None
        )
        return font, added_glyphs, added_codepoints

    base = load_font(base_path, decompile=True)
    min_font = load_font(min_path, decompile=True)
    reg_font = (
        min_font
        if regular_path == min_path
        else load_font(regular_path, decompile=True)
    )
    max_font = (
        min_font
        if max_path == min_path
        else reg_font
        if max_path == regular_path
        else load_font(max_path, decompile=True)
    )
    try:
        added_glyphs, added_codepoints = merge_masters_into_vf(
            base, min_font, reg_font, max_font, axis_tag=axis_tag
        )
        if output_path is not None:
            save_font_atomic(base, output_path)
            base.close()
            return None, added_glyphs, added_codepoints
        return base, added_glyphs, added_codepoints
    except Exception:
        base.close()
        raise
    finally:
        if max_font is not min_font and max_font is not reg_font:
            max_font.close()
        if reg_font is not min_font:
            reg_font.close()
        min_font.close()


def _align_cjk_wght_axis(base: TTFont, extra: TTFont) -> None:
    """Align Maple CJK's normalized default/avar mapping to the Latin wght axis."""
    latin_axis = base["fvar"].axes
    cjk_axis = extra["fvar"].axes
    if (
        len(latin_axis) == len(cjk_axis) == 1
        and latin_axis[0].axisTag == cjk_axis[0].axisTag == "wght"
        and latin_axis[0].minValue == cjk_axis[0].minValue == 100
        and latin_axis[0].maxValue == cjk_axis[0].maxValue == 800
        and cjk_axis[0].defaultValue == 400
    ):
        cjk_axis[0].defaultValue = latin_axis[0].defaultValue
        if "avar" in base:
            extra["avar"] = deepcopy(base["avar"])
        elif "avar" in extra:
            del extra["avar"]


def _normalized_avar_segments(font: TTFont) -> dict[str, dict[float, float]]:
    if "avar" not in font:
        return {}
    segments = getattr(font["avar"], "segments", {}) or {}
    return {
        tag: dict(mapping)
        for tag, mapping in segments.items()
        if any(key != value for key, value in mapping.items())
    }


def _validate_merge_inputs(base: TTFont, extra: TTFont) -> None:
    required_tables = (*VARIABLE_GLYF_TABLES, "cmap", "fvar", "head", "maxp")
    _require_tables(base, required_tables, "Base font")
    _require_tables(extra, required_tables, "Extra font")

    base_head = base.table("head")
    extra_head = extra.table("head")
    if base_head.unitsPerEm != extra_head.unitsPerEm:
        raise ValueError(
            "Cannot merge fonts with different UPEM values: "
            f"{base_head.unitsPerEm} != {extra_head.unitsPerEm}"
        )

    base_axes = [
        (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue)
        for axis in base["fvar"].axes
    ]
    extra_axes = [
        (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue)
        for axis in extra["fvar"].axes
    ]
    if base_axes != extra_axes:
        raise ValueError(
            "Cannot merge fonts with different variable axes: "
            f"{base_axes} != {extra_axes}"
        )

    base_avar = _normalized_avar_segments(base)
    extra_avar = _normalized_avar_segments(extra)
    if base_avar != extra_avar:
        raise ValueError(
            "Cannot merge fonts with incompatible avar mappings: "
            f"{base_avar} != {extra_avar}"
        )


def _merge_glyph_tables(
    base: TTFont, extra: TTFont
) -> tuple[list[str], dict[str, str]]:
    base_glyph_order = base.getGlyphOrder()
    glyphs_to_add, rename_map = resolve_glyph_additions(base, extra)
    if not glyphs_to_add:
        return [], {}
    _check_base_merge_metrics(base)
    _check_metric_variations(extra, "extra font")
    reverse_rename = {target: source for source, target in rename_map.items()}
    source_glyphs = [reverse_rename.get(name, name) for name in glyphs_to_add]

    base_glyf = base["glyf"]
    extra_glyf = extra["glyf"]
    base_hmtx = base["hmtx"]
    extra_hmtx = extra["hmtx"]
    base_gvar = base["gvar"]
    extra_gvar = extra["gvar"]

    # Copy shared components privately so composites retain both their own
    # variation tuples and all nested component variations.
    used = set(base_glyph_order) | set(extra.getGlyphOrder()) | set(glyphs_to_add)
    shared = set(base_glyph_order)
    for name in source_glyphs:
        glyph = extra_glyf[name]
        if glyph.isComposite():
            for component in glyph.components:
                child = component.glyphName
                if child in shared and child not in rename_map:
                    private = allocate_disambiguated_name(child, used)
                    used.add(private)
                    rename_map[child] = private
                    source_glyphs.append(child)
                    glyphs_to_add.append(private)
    strip_foreign_hints = not compatible_hint_programs(base, extra)
    updated_glyph_names = set(base_glyph_order) | set(glyphs_to_add)
    for dest_name, source_name in zip(glyphs_to_add, source_glyphs, strict=True):
        _copy_glyph_outline_and_metrics(
            source_name,
            base_glyf,
            base_hmtx,
            extra_glyf,
            extra_hmtx,
            dest_name=dest_name,
        )
        if strip_foreign_hints:
            clear_glyph_program(base_glyf.glyphs[dest_name])
        copied = base_glyf[dest_name]
        if copied.isComposite():
            for component in copied.components:
                target_name = rename_map.get(component.glyphName, component.glyphName)
                if target_name not in updated_glyph_names:
                    raise ValueError(f"missing component for {source_name}")
                component.glyphName = target_name
        base_gvar.variations[dest_name] = deepcopy(
            extra_gvar.variations.get(source_name, [])
        )

    _append_glyph_order(base, base_glyph_order, glyphs_to_add)
    return glyphs_to_add, rename_map


def _copy_glyph_outline_and_metrics(
    glyph_name: str,
    target_glyf: Any,
    target_hmtx: Any,
    source_glyf: Any,
    source_hmtx: Any,
    *,
    dest_name: str | None = None,
) -> None:
    target_name = dest_name or glyph_name
    target_glyf.glyphs[target_name] = deepcopy(source_glyf.glyphs[glyph_name])
    target_hmtx.metrics[target_name] = source_hmtx.metrics.get(glyph_name, (0, 0))


def _append_glyph_order(
    font: TTFont, base_glyph_order: list[str], glyphs_to_add: list[str]
) -> None:
    glyph_order = base_glyph_order + glyphs_to_add
    font.setGlyphOrder(glyph_order)
    font["maxp"].numGlyphs = len(glyph_order)


def _extract_single_subst(subtable: Any, lookup_type: int) -> dict[str, str] | None:
    inner = subtable
    if lookup_type == 7:
        if getattr(subtable, "ExtensionLookupType", None) != 1:
            return None
        inner = getattr(subtable, "ExtSubTable", None)
        if inner is None:
            return None
    elif lookup_type != 1:
        return None
    mapping = getattr(inner, "mapping", None)
    if mapping is None:
        return None
    return mapping


def _collect_single_substitutions(
    lookup_list: Any,
    lookup_indices: set[int],
) -> list[tuple[str, str]]:
    """Apply lookups in LookupList order with simultaneous per-lookup semantics."""
    result: dict[str, str] = {}
    for index in sorted(lookup_indices):
        lookup = lookup_list.Lookup[index]
        step: dict[str, str] = {}
        for subtable in lookup.SubTable:
            mapping = _extract_single_subst(subtable, lookup.LookupType)
            if mapping is None:
                continue
            for src, dst in mapping.items():
                step.setdefault(src, dst)
        for src, target in list(result.items()):
            if target in step:
                result[src] = step[target]
        for src, dst in step.items():
            result.setdefault(src, dst)
    return [(src, dst) for src, dst in result.items() if src != dst]


def _bake_variable_glyf(
    target_font: TTFont,
    substitutions: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    glyf = target_font["glyf"]
    # Decode gvar against the original contour/component counts before editing glyf.
    gvar = target_font["gvar"].variations if "gvar" in target_font else None

    copies: list[tuple[str, str]] = [
        (dst, src) for dst, src in substitutions if dst in glyf and src in glyf
    ]
    if not copies:
        return []

    order = list(target_font.getGlyphOrder())
    # Preserve direct parents in place so higher ancestors keep their outlines.
    replaced = {dst for dst, _ in copies}
    for name in order:
        if name in replaced:
            continue
        glyph = glyf[name]
        if glyph.isComposite() and any(
            c.glyphName in replaced for c in glyph.components
        ):
            copies.append((name, name))

    used = set(order)
    private: dict[str, str] = {}
    pending: list[tuple[str, Any]] = []
    index = 0
    while index < len(copies):
        dst, src = copies[index]
        index += 1
        glyph = deepcopy(glyf[src])
        if glyph.isComposite():
            for comp in glyph.components:
                if comp.glyphName in replaced:
                    if comp.glyphName not in private:
                        gid = len(order) + len(private)
                        candidate = f"maple.private.{gid}"
                        while candidate in used:
                            candidate += "_"
                        used.add(candidate)
                        private[comp.glyphName] = candidate
                        copies.append((candidate, comp.glyphName))
                    comp.glyphName = private[comp.glyphName]
        pending.append((dst, glyph))

    # Lazy tuple decoding needs the source contour counts, including in swaps.
    if gvar is not None:
        gvar_updates = [
            (dst, deepcopy(gvar.get(src, []))) for dst, src in copies if dst != src
        ]
        for dst, variations in gvar_updates:
            gvar[dst] = variations

    _copy_metric_variations(target_font, order, copies)
    for dst, glyph in pending:
        glyf.glyphs[dst] = glyph

    if private:
        # Touch per-glyph tables before extending glyphOrder.
        for tag in ("hmtx", "vmtx", "post"):
            if tag in target_font:
                _ = target_font[tag]
        new_order = order + list(private.values())
        if len(new_order) > 0xFFFF:
            raise ValueError("too many glyphs after feature freeze")
        target_font.setGlyphOrder(new_order)
        if "maxp" in target_font:
            target_font["maxp"].numGlyphs = len(new_order)

    return copies


def _copy_metric_variations(
    font: TTFont, order: list[str], copies: list[tuple[str, str]]
) -> None:
    for tag, advance, optional in (
        ("HVAR", "AdvWidthMap", ("LsbMap", "RsbMap")),
        ("VVAR", "AdvHeightMap", ("TsbMap", "BsbMap", "VOrgMap")),
    ):
        if tag not in font:
            continue
        table = font[tag].table
        # Only the advance has an implicit identity map when absent.
        if getattr(table, advance) is None:
            index_map = VarIdxMap()
            index_map.mapping = {name: gid for gid, name in enumerate(order)}
            setattr(table, advance, index_map)
        for field in (advance, *optional):
            index_map = getattr(table, field, None)
            if index_map is not None:
                mapping = index_map.mapping
                # Explicit DeltaSetIndexMaps may omit trailing glyphs, which reuse the last entry.
                missing_trailing: list[str] = []
                last_index: int | None = None
                for name in reversed(order):
                    if name in mapping:
                        last_index = mapping[name]
                        break
                    missing_trailing.append(name)
                if missing_trailing and last_index is None:
                    raise ValueError(f"missing metric variation index in {tag}.{field}")
                if last_index is not None:
                    for name in reversed(missing_trailing):
                        mapping[name] = last_index
                updates = {}
                for dst, src in copies:
                    if src not in mapping:
                        raise ValueError(
                            f"missing metric variation index for glyph {src}"
                        )
                    updates[dst] = mapping[src]
                mapping.update(updates)


def _copy_baked_metrics(
    target_font: TTFont,
    applied_metrics: list[tuple[str, str]],
) -> None:
    for tag in ("hmtx", "vmtx"):
        if tag not in target_font:
            continue
        metrics = target_font[tag].metrics
        snapshot = [
            (dst, metrics[src]) for dst, src in applied_metrics if src in metrics
        ]
        for dst, value in snapshot:
            metrics[dst] = value


_DEFAULT_LIVE_GSUB_FEATURES = frozenset(
    {"calt", "ccmp", "clig", "liga", "locl", "rclt", "rlig"}
)


def _cov_contains_any(cov: Any, a: str, b: str) -> bool:
    if cov is None:
        return False
    glyphs = getattr(cov, "glyphs", ())
    return a in glyphs or b in glyphs


def _cov_distinguishes(cov: Any, a: str, b: str) -> bool:
    if cov is None:
        return False
    glyphs = getattr(cov, "glyphs", ())
    return (a in glyphs) != (b in glyphs)


def _class_distinguishes(class_def: Any, a: str, b: str) -> bool:
    if class_def is None:
        return False
    defs = getattr(class_def, "classDefs", None) or {}
    return defs.get(a, 0) != defs.get(b, 0)


def _subtable_distinguishes_pair(sub: Any, lookup_type: int, a: str, b: str) -> bool:
    if sub is None:
        return False
    if lookup_type == 7:
        ext_type = getattr(sub, "ExtensionLookupType", None)
        ext_sub = getattr(sub, "ExtSubTable", None)
        if ext_type is None or ext_sub is None:
            return False
        return _subtable_distinguishes_pair(ext_sub, ext_type, a, b)
    if lookup_type in (1, 2):
        mapping = getattr(sub, "mapping", {})
        return mapping.get(a) != mapping.get(b)
    if lookup_type == 3:
        alternates = getattr(sub, "alternates", {})
        return alternates.get(a) != alternates.get(b)
    if lookup_type == 4:
        ligatures = getattr(sub, "ligatures", {})
        return (
            a in ligatures
            or b in ligatures
            or any(
                a in lig.Component or b in lig.Component
                for group in ligatures.values()
                for lig in group
            )
        )
    fmt = getattr(sub, "Format", None)
    if lookup_type == 5:
        if fmt == 1:
            return _cov_contains_any(getattr(sub, "Coverage", None), a, b) or any(
                a in rule.Input or b in rule.Input
                for rule_set in (getattr(sub, "SubRuleSet", None) or ())
                if rule_set is not None
                for rule in (getattr(rule_set, "SubRule", None) or ())
                if rule is not None
            )
        if fmt == 2:
            return _cov_distinguishes(
                getattr(sub, "Coverage", None), a, b
            ) or _class_distinguishes(getattr(sub, "ClassDef", None), a, b)
        if fmt == 3:
            return any(
                _cov_distinguishes(cov, a, b)
                for cov in (getattr(sub, "Coverage", None) or ())
            )
        return True
    if lookup_type == 6:
        if fmt == 1:
            return _cov_contains_any(getattr(sub, "Coverage", None), a, b) or any(
                a in rule.Backtrack
                or b in rule.Backtrack
                or a in rule.Input
                or b in rule.Input
                or a in rule.LookAhead
                or b in rule.LookAhead
                for rule_set in (getattr(sub, "ChainSubRuleSet", None) or ())
                if rule_set is not None
                for rule in (getattr(rule_set, "ChainSubRule", None) or ())
                if rule is not None
            )
        if fmt == 2:
            return (
                _cov_distinguishes(getattr(sub, "Coverage", None), a, b)
                or _class_distinguishes(getattr(sub, "BacktrackClassDef", None), a, b)
                or _class_distinguishes(getattr(sub, "InputClassDef", None), a, b)
                or _class_distinguishes(getattr(sub, "LookAheadClassDef", None), a, b)
            )
        if fmt == 3:
            return any(
                _cov_distinguishes(cov, a, b)
                for cov in (
                    *(getattr(sub, "BacktrackCoverage", None) or ()),
                    *(getattr(sub, "InputCoverage", None) or ()),
                    *(getattr(sub, "LookAheadCoverage", None) or ()),
                )
            )
        return True
    if lookup_type == 8 and fmt == 1:
        return _cov_contains_any(getattr(sub, "Coverage", None), a, b) or any(
            _cov_distinguishes(cov, a, b)
            for cov in (
                *(getattr(sub, "BacktrackCoverage", None) or ()),
                *(getattr(sub, "LookAheadCoverage", None) or ()),
            )
        )
    return True


def _lookup_distinguishes_any(lookup: Any, pairs: list[tuple[str, str]]) -> bool:
    if lookup is None:
        return False
    return any(
        _subtable_distinguishes_pair(sub, lookup.LookupType, a, b)
        for sub in (lookup.SubTable or ())
        for a, b in pairs
    )


def _positioned_glyphs(font: TTFont) -> set[str] | None:
    """Return explicit pair participants, or None for unverified positioning."""
    result: set[str] = set()
    if "GPOS" in font:
        lookups = font["GPOS"].table.LookupList
        if lookups is None:
            return None
        for lookup in lookups.Lookup:
            if lookup is None:
                continue
            for sub in lookup.SubTable:
                if sub is None:
                    continue
                if (
                    lookup.LookupType != 2
                    or sub.Format != 1
                    or sub.Coverage is None
                    or sub.PairSet is None
                ):
                    return None
                result.update(sub.Coverage.glyphs)
                result.update(
                    pair.SecondGlyph
                    for group in sub.PairSet
                    if group is not None
                    for pair in group.PairValueRecord
                )
    return result


def freeze_variable_gsub_features(
    target_font: TTFont,
    gsub_source_font: TTFont,
    tags: set[str],
) -> None:
    """Freeze single substitutions from GSUB while preserving variable gvar deltas."""
    if not tags or "GSUB" not in gsub_source_font:
        return
    gsub = gsub_source_font["GSUB"].table
    if gsub.FeatureList is None or gsub.LookupList is None:
        return

    indices: dict[str, set[int]] = {}
    for record in gsub.FeatureList.FeatureRecord:
        if record.Feature is not None:
            indices.setdefault(record.FeatureTag, set()).update(
                record.Feature.LookupListIndex
            )

    lookups = gsub.LookupList.Lookup
    baking = tags.intersection(indices)
    positioned = _positioned_glyphs(target_font)
    for tag in sorted(baking):
        if not indices[tag]:
            baking.remove(tag)
            continue
        if not all(
            0 <= idx < len(lookups)
            and lookups[idx] is not None
            and lookups[idx].SubTable
            and all(
                _extract_single_subst(sub, lookups[idx].LookupType) is not None
                for sub in lookups[idx].SubTable
            )
            for idx in indices[tag]
        ):
            logger.warning(
                "Skipped freezing %s: unsupported or contextual lookups", tag
            )
            baking.remove(tag)
        elif positioned is None or (
            positioned
            and any(
                a in positioned or b in positioned
                for a, b in _collect_single_substitutions(gsub.LookupList, indices[tag])
            )
        ):
            logger.warning(
                "Skipped freezing %s: GPOS may depend on substituted glyph IDs", tag
            )
            baking.remove(tag)

    # Allow idempotent shared substitutions such as cv99/locl, but not
    # chains whose intermediate glyphs would also be replaced.
    mappings = {
        idx: _collect_single_substitutions(gsub.LookupList, {idx})
        for tag in baking
        for idx in indices[tag]
    }
    replaced = {a for pairs in mappings.values() for a, _ in pairs}
    unsafe_shared = {
        idx for idx, pairs in mappings.items() if any(b in replaced for _, b in pairs)
    }
    # A skipped feature can itself share a lookup with another candidate.
    while baking:
        live = {idx for tag in indices.keys() - baking for idx in indices[tag]}
        live_default = {
            idx
            for tag in (indices.keys() - baking) & _DEFAULT_LIVE_GSUB_FEATURES
            for idx in indices[tag]
        }
        removed: set[str] = set()
        for tag in sorted(baking):
            tag_indices = indices[tag]
            if not tag_indices.isdisjoint(live & unsafe_shared):
                logger.warning("Skipped freezing %s: shared GSUB lookup", tag)
                removed.add(tag)
                continue
            min_idx = min(tag_indices)
            tag_pairs = _collect_single_substitutions(gsub.LookupList, tag_indices)
            if any(
                idx > min_idx
                and idx not in tag_indices
                and 0 <= idx < len(lookups)
                and _lookup_distinguishes_any(lookups[idx], tag_pairs)
                for idx in live_default
            ):
                logger.warning(
                    "Skipped freezing %s: live GSUB lookup depends on substituted glyph IDs",
                    tag,
                )
                removed.add(tag)
        if not removed:
            break
        baking -= removed
    if not baking:
        return
    enabled = {idx for tag in baking for idx in indices[tag]}
    substitutions = _collect_single_substitutions(gsub.LookupList, enabled)
    if substitutions:
        applied = _bake_variable_glyf(target_font, substitutions)
        _copy_baked_metrics(target_font, applied)

    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag in baking and record.Feature is not None:
            record.Feature.LookupListIndex = []
            record.Feature.LookupCount = 0
