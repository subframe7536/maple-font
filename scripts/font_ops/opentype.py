from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, cast

from scripts.font_ops.names import set_font_name
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Callable

    from scripts.font_ops.fonttools import TTFont


class _OTTables(Protocol):
    AxisRecord: Callable[[], Any]
    AxisRecordArray: Callable[[], Any]
    AxisValue: Callable[[], Any]
    AxisValueArray: Callable[[], Any]


def add_ital_axis_to_stat(font: TTFont):
    """Add a fake ``ital`` axis to italic variable fonts."""
    logger.debug("Add italic STAT axis")
    from fontTools.ttLib.tables import otTables as ot

    ot_tables = cast("_OTTables", ot)
    name = font["name"]
    stat_table = font["STAT"].table
    axes = stat_table.DesignAxisRecord.Axis if stat_table.DesignAxisRecord else []
    if any(axis.AxisTag == "ital" for axis in axes):
        return
    name_id = name._findUnusedNameID()
    set_font_name(font, "Italic", name_id, True)

    axis_factory = ot_tables.AxisRecord
    axis = axis_factory()
    axis.AxisTag = "ital"
    axis.AxisOrdering = len(stat_table.DesignAxisRecord.Axis)
    axis.AxisNameID = name_id
    stat_table.DesignAxisRecord.Axis.append(axis)
    stat_table.DesignAxisCount += 1

    axis_value_factory = ot_tables.AxisValue
    axis_value = axis_value_factory()
    axis_value.AxisIndex = axis.AxisOrdering
    axis_value.Flags = 0
    axis_value.Format = 1
    axis_value.ValueNameID = name_id
    axis_value.Value = 1.0
    if stat_table.AxisValueArray is None:
        axis_value_array_factory = ot_tables.AxisValueArray
        stat_table.AxisValueArray = axis_value_array_factory()
        stat_table.AxisValueArray.AxisValue = []
        stat_table.AxisValueCount = 0
    stat_table.AxisValueArray.AxisValue.append(axis_value)
    stat_table.AxisValueCount += 1


def add_weight_axis_values_to_stat(font: TTFont, italic: bool = False) -> None:
    """Expose each named weight instance through the STAT table."""
    if "fvar" not in font or "STAT" not in font or "name" not in font:
        return

    stat_table = font["STAT"].table
    axes = stat_table.DesignAxisRecord.Axis
    weight_axis_index = next(
        (index for index, axis in enumerate(axes) if axis.AxisTag == "wght"), None
    )
    if weight_axis_index is None:
        return

    from fontTools.ttLib.tables import otTables as ot

    ot_tables = cast("_OTTables", ot)

    if stat_table.AxisValueArray is None:
        axis_value_array_factory = ot_tables.AxisValueArray
        stat_table.AxisValueArray = axis_value_array_factory()
        stat_table.AxisValueArray.AxisValue = []

    values = stat_table.AxisValueArray.AxisValue
    existing_values = {
        float(value.Value): value
        for value in values
        if value.AxisIndex == weight_axis_index and value.Format in (1, 3)
    }
    default_weight = next(
        axis.defaultValue for axis in font["fvar"].axes if axis.axisTag == "wght"
    )
    for instance in font["fvar"].instances:
        weight = float(instance.coordinates.get("wght", default_weight))
        value_name_id = instance.subfamilyNameID
        if italic:
            instance_name = font["name"].getDebugName(value_name_id) or "Regular"
            weight_name = instance_name.removesuffix("Italic").rstrip() or "Regular"
            value_name_id = _find_or_add_name_id(font, weight_name)
        existing_value = existing_values.get(weight)
        if existing_value is not None:
            existing_value.ValueNameID = value_name_id
            existing_value.Flags = (existing_value.Flags & ~2) | (
                2 if weight == default_weight else 0
            )
            continue
        axis_value_factory = ot_tables.AxisValue
        value = axis_value_factory()
        value.Format = 1
        value.AxisIndex = weight_axis_index
        value.Flags = 2 if weight == default_weight else 0
        value.ValueNameID = value_name_id
        value.Value = weight
        values.append(value)
        existing_values[weight] = value
    stat_table.AxisValueCount = len(values)


def normalize_googlefonts_stat(font: TTFont, *, italic: bool = False) -> None:
    """Align STAT Regular elided fallback and Roman/Italic ital axis with Google Fonts."""
    if "STAT" not in font or "name" not in font:
        return

    from fontTools.ttLib.tables import otTables as ot

    ot_tables = cast("_OTTables", ot)
    stat_table = font["STAT"].table
    axes = stat_table.DesignAxisRecord.Axis if stat_table.DesignAxisRecord else []
    weight_axis_index = next(
        (index for index, axis in enumerate(axes) if axis.AxisTag == "wght"), None
    )
    if stat_table.AxisValueArray is not None and weight_axis_index is not None:
        values = stat_table.AxisValueArray.AxisValue
        wght_values = [
            value
            for value in values
            if value.Format in (1, 3) and value.AxisIndex == weight_axis_index
        ]
        bold_value = next(
            (
                float(value.Value)
                for value in wght_values
                if (font["name"].getDebugName(value.ValueNameID) or "").strip()
                == "Bold"
            ),
            None,
        )
        if bold_value is None:
            bold_value = next(
                (
                    float(value.Value)
                    for value in wght_values
                    if float(value.Value) == 700.0
                ),
                None,
            )
        if bold_value is not None:
            for value in wght_values:
                val_name = (font["name"].getDebugName(value.ValueNameID) or "").strip()
                if (
                    bool(value.Flags & 2)
                    or val_name == "Regular"
                    or (val_name == "" and float(value.Value) == 400.0)
                ) and float(value.Value) != bold_value:
                    value.Format = 3
                    value.Flags = 2
                    value.LinkedValue = bold_value

    if not italic and not any(axis.AxisTag == "ital" for axis in axes):
        italic_name_id = _find_or_add_name_id(font, "Italic")
        roman_name_id = _find_or_add_name_id(font, "Roman")
        if stat_table.DesignAxisRecord is None:
            stat_table.DesignAxisRecord = ot_tables.AxisRecordArray()
            stat_table.DesignAxisRecord.Axis = []
        axis = ot_tables.AxisRecord()
        axis.AxisTag = "ital"
        axis.AxisOrdering = max((a.AxisOrdering for a in axes), default=-1) + 1
        axis.AxisNameID = italic_name_id
        stat_table.DesignAxisRecord.Axis.append(axis)
        stat_table.DesignAxisCount = len(stat_table.DesignAxisRecord.Axis)
        axis_index = len(stat_table.DesignAxisRecord.Axis) - 1

        if stat_table.AxisValueArray is None:
            stat_table.AxisValueArray = ot_tables.AxisValueArray()
            stat_table.AxisValueArray.AxisValue = []
        axis_value = ot_tables.AxisValue()
        axis_value.AxisIndex = axis_index
        axis_value.Flags = 2
        axis_value.Format = 3
        axis_value.ValueNameID = roman_name_id
        axis_value.Value = 0.0
        axis_value.LinkedValue = 1.0
        stat_table.AxisValueArray.AxisValue.append(axis_value)
        stat_table.AxisValueCount = len(stat_table.AxisValueArray.AxisValue)


def _find_or_add_name_id(font: TTFont, value: str) -> int:
    reserved = {1, 2, 4, 6, 16, 17, 25}
    for record in font["name"].names:
        if record.nameID in reserved:
            continue
        try:
            if record.toUnicode() == value:
                return int(record.nameID)
        except UnicodeDecodeError:
            continue
    name_id = font["name"]._findUnusedNameID()
    set_font_name(font, value, name_id)
    return name_id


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
