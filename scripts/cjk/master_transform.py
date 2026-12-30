"""Outline and metric changes applied to CJK source masters and merged bases."""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING

from fontTools.misc.transform import Transform
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen

from scripts.cjk.outlines import as_fonttools_glyph_mapping
from scripts.font_ops.transform.cjk import decompose_glyf_composite
from scripts.font_ops.transform.glyph import clear_glyph_program
from scripts.font_ops.variable import get_unicode_cmap

if TYPE_CHECKING:
    from scripts.cjk.config.models import CJKBuildConfig, CJKTransformConfig
    from scripts.font_ops.fonttools import TTFont


def apply_horizontal_metrics(font: TTFont, config: CJKBuildConfig) -> None:
    """Apply Maple Mono horizontal metrics to font."""
    for attr, value in config.hhea_metrics.items():
        setattr(font["hhea"], attr, value)
    for attr, value in config.os2_metrics.items():
        if hasattr(font["OS/2"], attr):
            setattr(font["OS/2"], attr, value)
    for attr, value in config.post_metrics.items():
        setattr(font["post"], attr, value)


def transform_glyph(
    font: TTFont,
    glyph_name: str,
    transform: CJKTransformConfig,
) -> None:
    """Apply configured scale and translation to one glyf glyph."""
    if "glyf" not in font:
        return
    glyf = font["glyf"]
    glyph = glyf[glyph_name]
    is_identity = (
        transform.x_scale,
        transform.y_scale,
        transform.x_shift,
        transform.y_shift,
    ) == (1, 1, 0, 0)
    if glyph.isComposite():
        for component in glyph.components:
            # The referenced outline already includes the global translation.
            if hasattr(component, "x") and hasattr(component, "y"):
                component.x = round(component.x * transform.x_scale)
                component.y = round(component.y * transform.y_scale)
        if not is_identity:
            clear_glyph_program(glyph)
    elif getattr(glyph, "numberOfContours", 0) > 0:
        coordinates = glyph.coordinates
        if coordinates is None:
            coordinates, _, _ = glyph.getCoordinates(glyf)
            glyph.coordinates = coordinates
        coordinates.scale((transform.x_scale, transform.y_scale))
        coordinates.translate((transform.x_shift, transform.y_shift))
        coordinates.toInt()
        if not is_identity:
            clear_glyph_program(glyph)
    glyph.recalcBounds(glyf)


def normalize_widths(
    font: TTFont,
    config: CJKBuildConfig,
    glyph_names: set[str] | None = None,
    protected_glyphs: set[str] | None = None,
) -> None:
    """Normalize CJK glyph advance widths without changing outlines."""
    target_glyphs, zero_width_glyphs = width_target_glyphs(
        font, glyph_names, protected_glyphs
    )
    for glyph_name in target_glyphs:
        if glyph_name not in font["hmtx"].metrics:
            continue
        _, lsb = font["hmtx"].metrics[glyph_name]
        width = (
            0
            if glyph_name in zero_width_glyphs
            else config.transform.target_advance_width
        )
        font["hmtx"].metrics[glyph_name] = (width, lsb)
    if "hhea" in font:
        font["hhea"].advanceWidthMax = config.transform.target_advance_width
    if "HVAR" in font:
        del font["HVAR"]


def width_target_glyphs(
    font: TTFont,
    glyph_names: set[str] | None = None,
    protected_glyphs: set[str] | None = None,
) -> tuple[set[str], set[str]]:
    """Resolve glyphs affected by width normalization."""
    cmap = get_unicode_cmap(font)
    zero_width_glyphs = {
        glyph
        for cp, glyph in cmap.items()
        if 0x0300 <= cp <= 0x036F or unicodedata.category(chr(cp)) == "Mn"
    }
    zero_width_glyphs.add(".notdef")
    target_glyphs = (
        glyph_names if glyph_names is not None else set(font.getGlyphOrder())
    )
    if protected_glyphs:
        target_glyphs = target_glyphs - protected_glyphs
    return target_glyphs, zero_width_glyphs


def apply_source_master_transform(font: TTFont, config: CJKBuildConfig) -> None:
    """Apply configured outline transform to a freshly instantiated source master."""
    if "fvar" in font or "gvar" in font:
        raise ValueError(
            "source master transforms require a fully instantiated static font"
        )
    target_glyphs, zero_width_glyphs = width_target_glyphs(font)
    transform_glyphs = {
        glyph_name
        for glyph_name in target_glyphs
        if glyph_name in font["hmtx"].metrics and glyph_name not in zero_width_glyphs
    }

    if "CFF " in font or "CFF2" in font:
        transform_cff_source_glyphs(font, config.transform, transform_glyphs)
        if config.transform.x_scale != 1.0 or config.transform.x_shift:
            for glyph_name in transform_glyphs:
                advance_width, lsb = font["hmtx"].metrics[glyph_name]
                font["hmtx"].metrics[glyph_name] = (
                    advance_width,
                    round(lsb * config.transform.x_scale) + config.transform.x_shift,
                )
    else:
        glyf = font["glyf"]
        t = config.transform
        if (t.x_scale, t.y_scale, t.x_shift, t.y_shift) != (1, 1, 0, 0):
            # Snapshot before the child geometry changes, as in the native path.
            flattened = {}
            for name in font.getGlyphOrder():
                glyph = glyf[name]
                selected = name in transform_glyphs
                if glyph.isComposite() and any(
                    selected != (comp.glyphName in transform_glyphs)
                    or (
                        selected
                        and (hasattr(comp, "transform") or not hasattr(comp, "x"))
                    )
                    for comp in glyph.components
                ):
                    # Selected coordinates are rounded after the full transform.
                    flattened[name] = decompose_glyf_composite(
                        glyf, name, round_coordinates=not selected
                    )
            for name, glyph in flattened.items():
                glyph.recalcBounds(glyf)
                glyf[name] = glyph
        composites: list[str] = []
        for glyph_name in transform_glyphs:
            if glyf[glyph_name].isComposite():
                composites.append(glyph_name)
            transform_glyph(font, glyph_name, config.transform)
        for glyph_name in composites:
            glyf[glyph_name].recalcBounds(glyf)
        for glyph_name in transform_glyphs:
            glyph = glyf[glyph_name]
            if getattr(glyph, "numberOfContours", 0) != 0 and hasattr(glyph, "xMin"):
                advance_width, _ = font["hmtx"].metrics[glyph_name]
                font["hmtx"].metrics[glyph_name] = (advance_width, glyph.xMin)


def transform_cff_source_glyphs(
    font: TTFont,
    transform: CJKTransformConfig,
    glyph_names: set[str],
) -> None:
    """Apply configured source-master transform to CFF/CFF2 outlines."""
    transform_cff_glyphs(
        font,
        Transform(
            transform.x_scale,
            0,
            0,
            transform.y_scale,
            transform.x_shift,
            transform.y_shift,
        ),
        glyph_names,
    )


def transform_cff_glyphs(
    font: TTFont,
    glyph_transform: Transform,
    glyph_names: set[str] | None = None,
) -> None:
    """Draw CFF/CFF2 glyphs through an affine transform."""
    table_tag = "CFF2" if "CFF2" in font else "CFF " if "CFF " in font else None
    if table_tag is None:
        return

    is_cff2 = table_tag == "CFF2"
    top_dict = font.table(table_tag).cff.topDictIndex[0]
    char_strings = top_dict.CharStrings
    glyph_set = font.getGlyphSet()
    target_glyphs = (
        glyph_names if glyph_names is not None else set(font.getGlyphOrder())
    )

    for glyph_name in target_glyphs:
        if glyph_name not in char_strings or glyph_name not in glyph_set:
            continue
        pen = T2CharStringPen(None, as_fonttools_glyph_mapping(glyph_set), CFF2=is_cff2)
        glyph_set[glyph_name].draw(TransformPen(pen, glyph_transform))
        old_char_string = char_strings[glyph_name]
        char_strings[glyph_name] = pen.getCharString(
            private=old_char_string.private,
            globalSubrs=old_char_string.globalSubrs,
        )
