from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib.removeOverlaps import removeOverlaps

from scripts.cjk.feature_filter import CNFeatureFilter
from scripts.cjk.italic import update_italic_metadata
from scripts.cjk.master_transform import apply_horizontal_metrics, normalize_widths
from scripts.cjk.outlines import convert_cff_static_to_glyf
from scripts.feature.catalog import CJK_FEATURES
from scripts.feature.compiler import generate_fea_string_cn_only
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.metadata import sync_ribbi_style_metadata
from scripts.font_ops.names import is_ribbi_bold, set_font_name, update_font_names
from scripts.font_ops.variable import (
    drop_font_tables,
    freeze_variable_gsub_features,
    recalculate_font_metrics,
    weight_axis,
)
from scripts.utils.logging import TaskName, log_task, logger
from scripts.utils.native import load_native_module

if TYPE_CHECKING:
    from scripts.cjk.config.models import CJKBuildConfig
    from scripts.font_ops.names import FontNameConfig

RESERVED_NAME_IDS = {1, 2, 4, 6, 16, 17, 25}


def remove_mac_name_records(font: TTFont) -> bool:
    """Remove legacy Mac name records from a font."""
    if "name" not in font:
        return False
    before = len(font["name"].names)
    font["name"].removeNames(platformID=1)
    return len(font["name"].names) != before


def prune_stat(font: TTFont) -> None:
    """Prune STAT table to weight axis only, remapping AxisValue references."""
    if "STAT" not in font:
        return
    stat = font["STAT"].table
    if not getattr(stat, "DesignAxisRecord", None):
        return
    old_axes = list(stat.DesignAxisRecord.Axis)
    index_map: dict[int, int] = {}
    axes = []
    for old_index, axis in enumerate(old_axes):
        if axis.AxisTag == "wght":
            index_map[old_index] = len(axes)
            axes.append(axis)
    stat.DesignAxisRecord.Axis = axes
    stat.DesignAxisRecord.AxisCount = len(axes)
    stat.DesignAxisCount = len(axes)
    axis_value_array = getattr(stat, "AxisValueArray", None)
    if axis_value_array is not None:
        kept_values = []
        for axis_value in axis_value_array.AxisValue:
            if getattr(axis_value, "Format", None) == 4:
                records = list(getattr(axis_value, "AxisValueRecord", ()))
                if all(r.AxisIndex in index_map for r in records):
                    for r in records:
                        r.AxisIndex = index_map[r.AxisIndex]
                    kept_values.append(axis_value)
            elif getattr(axis_value, "AxisIndex", None) in index_map:
                axis_value.AxisIndex = index_map[axis_value.AxisIndex]
                kept_values.append(axis_value)
        axis_value_array.AxisValue = kept_values
        stat.AxisValueCount = len(kept_values)


def recalculate_font(font: TTFont, config: CJKBuildConfig) -> None:
    """Recalculate common font metrics."""
    recalculate_font_metrics(font)
    if "OS/2" in font:
        font["OS/2"].xAvgCharWidth = config.transform.target_advance_width // 2


def load_feature_variable_font(input_path: Path) -> TTFont:
    """Load and validate the Maple feature variable font used as merge base."""
    logger.debug("Load feature variable font: path=%s", input_path)
    font = load_font(input_path, decompile=True)
    if "fvar" not in font:
        raise ValueError(f"Font is missing fvar table: {input_path}")
    axis = weight_axis(font)
    if axis is None:
        raise ValueError(f"Font is missing wght axis: {input_path}")
    return font


def update_variable_font_names(
    font: TTFont,
    subfamily: str,
    config: CJKBuildConfig,
    font_config: FontNameConfig,
) -> None:
    """Update variable font naming after merging CJK glyphs into the feature base."""
    family_name = config.naming.family_name
    full_name = f"{family_name} {subfamily}"
    postscript_name = f"{config.naming.postscript_prefix}-{subfamily.replace(' ', '')}"
    name_table = font["name"]
    move_fvar_instances_from_reserved_name_ids(font)
    for name_id in RESERVED_NAME_IDS:
        name_table.removeNames(nameID=name_id)

    update_font_names(
        font=font,
        font_config=font_config,
        family_name=family_name,
        style_name=subfamily,
        full_name=full_name,
        postscript_name=postscript_name,
        is_skip_subfamily=False,
        preferred_family_name=family_name,
        preferred_style_name=subfamily,
    )
    variations_postscript_prefix = (
        f"{config.naming.postscript_prefix}-Italic"
        if subfamily.endswith("Italic")
        else config.naming.postscript_prefix
    )
    set_font_name(font, variations_postscript_prefix, 25)


def move_fvar_instances_from_reserved_name_ids(font: TTFont) -> None:
    """Keep fvar instance names independent from family/style name records."""
    if "fvar" not in font or "name" not in font:
        return
    name_table = font["name"]
    next_name_id = max((record.nameID for record in name_table.names), default=255)
    next_name_id = max(next_name_id, 255) + 1
    for instance in font["fvar"].instances:
        for attr in ("subfamilyNameID", "postscriptNameID"):
            current_id = getattr(instance, attr, 0xFFFF)
            if current_id not in RESERVED_NAME_IDS:
                continue
            name = name_table.getDebugName(current_id)
            if not name:
                continue
            replacement = find_name_id(name_table, name, RESERVED_NAME_IDS)
            if replacement is None:
                replacement = next_name_id
                next_name_id += 1
                name_table.setName(name, replacement, 3, 1, 0x409)
            setattr(instance, attr, replacement)


def find_name_id(name_table: Any, value: str, excluded: set[int]) -> int | None:
    """Find an existing name ID for a string outside a reserved ID set."""
    for record in name_table.names:
        if record.nameID in excluded:
            continue
        try:
            if record.toUnicode() == value:
                return int(record.nameID)
        except UnicodeDecodeError:
            continue
    return None


def freeze_base_variable_feature(font: TTFont, feature_tag: str) -> None:
    """Bake a configured freeze_feature into a CJK variable base font."""
    cjk_tags = frozenset(feature.tag for feature in CJK_FEATURES)
    if feature_tag not in cjk_tags:
        freeze_variable_gsub_features(font, font, {feature_tag})
        return
    glyph_order = font.getGlyphOrder()
    fea_source = CNFeatureFilter(set(glyph_order))(generate_fea_string_cn_only())
    if not fea_source.strip():
        return
    cn_feat_font = TTFont(recalcTimestamp=False)
    try:
        cn_feat_font.setGlyphOrder(list(glyph_order))
        if "name" in font:
            cn_feat_font["name"] = deepcopy(font["name"])
        addOpenTypeFeaturesFromString(cn_feat_font, fea_source)
        freeze_variable_gsub_features(font, cn_feat_font, {feature_tag})
    finally:
        cn_feat_font.close()


def finalize_variable_font(
    font: TTFont,
    added_glyphs: set[str],
    protected_glyphs: set[str],
    subfamily: str,
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    is_italic: bool = False,
) -> None:
    """Apply final metrics, naming, axis, and table cleanup."""
    apply_horizontal_metrics(font, config)
    if is_italic:
        update_italic_metadata(font, config.transform.italic_angle)
    normalize_widths(
        font, config, glyph_names=added_glyphs, protected_glyphs=protected_glyphs
    )
    if config.freeze_feature is not None:
        freeze_base_variable_feature(font, config.freeze_feature)
    prune_stat(font)
    recalculate_font(font, config)
    update_variable_font_names(font, subfamily, config, font_config)


_OVERLAP_SIMPLE_FLAG = 0x40
_OVERLAP_COMPOUND_FLAG = 0x0400


def _clear_glyf_overlap_flags(font: TTFont) -> None:
    if "glyf" not in font:
        return
    glyf = font["glyf"]
    for glyph_name in font.getGlyphOrder():
        if glyph_name not in glyf:
            continue
        glyph = glyf[glyph_name]
        if glyph.isComposite():
            for comp in glyph.components:
                comp.flags &= ~_OVERLAP_COMPOUND_FLAG
        elif getattr(glyph, "flags", None):
            for idx, flag in enumerate(glyph.flags):
                glyph.flags[idx] = flag & ~_OVERLAP_SIMPLE_FLAG


def _remove_static_overlaps(instance: TTFont, output_path: str) -> None:
    """Remove overlaps using ``maple_font_native`` when available, else FontTools."""
    native = load_native_module(allow_download=False)
    if native is not None and hasattr(native, "remove_overlaps"):
        buf = BytesIO()
        instance.save(buf)
        cleaned_bytes = native.remove_overlaps(buf.getvalue(), None, True, False)
        Path(output_path).write_bytes(cleaned_bytes)
        return
    removeOverlaps(instance)
    _clear_glyf_overlap_flags(instance)
    instance.save(output_path)


def finalize_static_font_instance(
    instance: TTFont,
    output_path: str,
    name: str,
    is_italic: bool,
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    *,
    remove_overlaps: bool = True,
) -> None:
    """Apply static font cleanup and save one instantiated font."""
    subfamily = (f"{name} Italic" if is_italic else name).replace(
        "Regular Italic", "Italic"
    )
    style_compact = subfamily.replace(" ", "")
    is_bold = is_ribbi_bold(style_compact)
    if "CFF " in instance:
        if is_italic:
            update_italic_metadata(
                instance, config.transform.italic_angle, is_bold=is_bold
            )
        convert_cff_static_to_glyf(instance)
        recalculate_font(instance, config)

    sync_ribbi_style_metadata(instance, is_bold=is_bold, is_italic=is_italic)

    postscript_name = f"{config.naming.postscript_prefix}-{style_compact}"
    update_font_names(
        font=instance,
        font_config=font_config,
        family_name=config.naming.family_name,
        style_name=subfamily,
        full_name=f"{config.naming.family_name} {subfamily}",
        postscript_name=postscript_name,
        is_skip_subfamily=True,
    )
    drop_font_tables(instance, ("kern", "GPOS"))
    remove_mac_name_records(instance)
    if remove_overlaps:
        _remove_static_overlaps(instance, output_path)
    else:
        instance.save(output_path)
    log_task(TaskName.CJK, task_label=config.locale_name.lower()).info(
        "Instantiate CJK base static font to %s", output_path
    )
