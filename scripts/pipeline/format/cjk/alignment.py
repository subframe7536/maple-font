from __future__ import annotations

from typing import TYPE_CHECKING

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.ttLib.tables._g_l_y_f import (
    SCALE_COMPONENT_OFFSET_DEFAULT,
    SCALED_COMPONENT_OFFSET,
    UNSCALED_COMPONENT_OFFSET,
    GlyphComponent,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from scripts.font_ops.fonttools import TTFont

_CJK_ITALIC_SHIFT_PER_EM = -0.08


def _shift_component(component: GlyphComponent, shift: int, child_shift: int) -> None:
    # Point attachments already follow the translated points of earlier components.
    if hasattr(component, "firstPt"):
        return

    if not hasattr(component, "transform"):
        component.x += shift - child_shift
        return

    (xx, xy), (yx, yy) = component.transform
    transform = Transform(xx, xy, yx, yy, 0, 0)
    flags = component.flags
    scaled_offset = flags & SCALED_COMPONENT_OFFSET or (
        not flags & UNSCALED_COMPONENT_OFFSET and SCALE_COMPONENT_OFFSET_DEFAULT
    )
    if scaled_offset:
        # An offset applied before the component transform shares the child's
        # coordinate space.
        dx, dy = transform.inverse().transformVector((shift, 0))
        dx -= child_shift
    else:
        dx, dy = shift - xx * child_shift, -xy * child_shift

    component.x += otRound(dx)
    component.y += otRound(dy)


def align_cjk_italic_glyphs(font: TTFont, glyph_names: Iterable[str]) -> None:
    """Shift the imported glyphs left once, without changing their advance widths."""
    glyf = font["glyf"]
    metrics = font.table("hmtx").metrics
    shift = otRound(font.table("head").unitsPerEm * _CJK_ITALIC_SHIFT_PER_EM)
    shifted = {
        name: glyf[name]
        for name in glyph_names
        if name in glyf and glyf[name].numberOfContours != 0
    }

    previous_x_min = {name: glyph.xMin for name, glyph in shifted.items()}

    # Move outlines and adjust component offsets relative to the child's move.
    # Keep gvar deltas unchanged: only the default coordinates move.
    for glyph in shifted.values():
        if glyph.isComposite():
            for component in glyph.components:
                child_shift = shift if component.glyphName in shifted else 0
                _shift_component(component, shift, child_shift)
        else:
            glyph.coordinates.translate((shift, 0))

    bounds_done: set[str] = set()
    for name, glyph in shifted.items():
        if name not in bounds_done:
            glyph.recalcBounds(glyf, boundsDone=bounds_done)
            bounds_done.add(name)
        advance, lsb = metrics[name]
        # Keep xMin - lsb invariant so the horizontal phantom points don't move.
        metrics[name] = (advance, lsb + glyph.xMin - previous_x_min[name])
