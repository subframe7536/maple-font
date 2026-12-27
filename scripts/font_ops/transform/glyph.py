from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.ttLib.tables import ttProgram
from ufo2ft.filters import BaseFilter

from scripts.font_ops.hinting import has_ttfautohint_composite_bookkeeping

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

    from fontTools.ttLib.tables._g_l_y_f import Glyph
    from ufoLib2 import Font as UFOFont

    from scripts.font_ops.fonttools import TTFont

# Type aliases
Coordinate = tuple[float, float]


@dataclass(frozen=True)
class GlyphWidthScaleParams:
    scale_x: float
    scale_y: float
    match_width: int
    target_width: int
    translate_x: float = 0.0
    apply_thicken: bool = True


def reduce_glyph_side_bearings(
    font: TTFont,
    glyph_names: Iterable[str],
    width_mapping: Mapping[int, int],
) -> None:
    """Reduce advances symmetrically without scaling glyph outlines."""
    glyf = font["glyf"]
    hmtx = font["hmtx"]
    target_widths = {
        glyph_name: width_mapping[advance]
        for glyph_name in glyph_names
        if glyph_name in hmtx.metrics
        and (advance := hmtx.metrics[glyph_name][0]) in width_mapping
        and width_mapping[advance] != advance
    }

    shifts = {
        name: round((width - hmtx.metrics[name][0]) / 2)
        for name, width in target_widths.items()
    }
    affected_composites: list[str] = []
    for glyph_name, target_width in target_widths.items():
        glyph = glyf[glyph_name]
        advance, lsb = hmtx.metrics[glyph_name]
        shift_x = round((target_width - advance) / 2)

        if glyph.isComposite():
            for component in glyph.components:
                child_shift = shifts.get(component.glyphName, 0)
                matrix = getattr(component, "transform", ((1, 0), (0, 1)))
                dx = shift_x - round(matrix[0][0] * child_shift)
                dy = -round(matrix[0][1] * child_shift)
                if not dx and not dy:
                    continue
                if not hasattr(component, "x"):
                    raise ValueError(
                        "Cannot adjust point-aligned composite side bearings: "
                        f"{glyph_name}"
                    )
                component.x += dx
                component.y += dy
            affected_composites.append(glyph_name)
        elif glyph.numberOfContours > 0:
            glyph.coordinates.translate((shift_x, 0))
            glyph.coordinates.toInt()
            glyph.recalcBounds(glyf)

        hmtx.metrics[glyph_name] = (target_width, lsb + shift_x)

    if shifts:
        for glyph_name in font.getGlyphOrder():
            if glyph_name in target_widths or glyph_name not in glyf:
                continue
            glyph = glyf[glyph_name]
            if not glyph.isComposite():
                continue
            touched = False
            for component in glyph.components:
                child_shift = shifts.get(component.glyphName, 0)
                if not child_shift:
                    continue
                matrix = getattr(component, "transform", ((1, 0), (0, 1)))
                dx = -round(matrix[0][0] * child_shift)
                dy = -round(matrix[0][1] * child_shift)
                if not dx and not dy:
                    continue
                if not hasattr(component, "x"):
                    raise ValueError(
                        "Cannot adjust point-aligned composite side bearings: "
                        f"{glyph_name}"
                    )
                component.x += dx
                component.y += dy
                touched = True
            if touched:
                affected_composites.append(glyph_name)

    bounds_done: set[str] = set()
    for glyph_name in affected_composites:
        glyph = glyf[glyph_name]
        glyph.recalcBounds(glyf, boundsDone=bounds_done)
        bounds_done.add(glyph_name)
        if glyph_name in hmtx.metrics:
            new_lsb = glyph.xMin if hasattr(glyph, "xMin") else 0
            hmtx.metrics[glyph_name] = (hmtx.metrics[glyph_name][0], new_lsb)

    update_advance_width_max(font, hmtx)


def update_advance_width_max(font: TTFont, hmtx: Any | None = None) -> None:
    metrics = (
        hmtx.metrics
        if hmtx is not None
        else font["hmtx"].metrics
        if "hmtx" in font
        else None
    )
    if "hhea" in font and metrics:
        font.table("hhea").advanceWidthMax = max(
            advance for advance, _ in metrics.values()
        )


def clear_glyph_program(glyph: Glyph) -> None:
    program = getattr(glyph, "program", None)
    if program is not None and program.getBytecode():
        glyph.program = ttProgram.Program()


def _reject_non_identity_transform_on_composite_hinted_font(font: TTFont) -> None:
    if has_ttfautohint_composite_bookkeeping(font):
        raise ValueError(
            "Cannot apply non-identity geometry transforms to a font with "
            "ttfautohint composite hinting (.ttfautohint present); use an unhinted "
            "base font (--no-hinted) before CJK geometry transforms and apply final "
            "hinting afterward, or disable ttfautohint_param.hint_composites."
        )


def _recalculate_composite_metrics(
    glyf: Any,
    hmtx: Any,
    glyph_order: Iterable[str],
    modified_glyphs: Collection[str],
) -> None:
    """Refresh bounds, LSB, and stale hints for composites affected directly or transitively."""
    if not modified_glyphs:
        return
    affected_cache: dict[str, bool] = {}

    def is_affected(name: str, visiting: set[str]) -> bool:
        if name in affected_cache:
            return affected_cache[name]
        if name in modified_glyphs:
            affected_cache[name] = True
            return True
        if name in visiting or name not in glyf:
            return False
        glyph = glyf[name]
        if not glyph.isComposite():
            affected_cache[name] = False
            return False
        visiting.add(name)
        affected = any(
            is_affected(component.glyphName, visiting) for component in glyph.components
        )
        visiting.remove(name)
        affected_cache[name] = affected
        return affected

    bounds_done: set[str] = set()
    for glyph_name in glyph_order:
        if glyph_name not in glyf:
            continue
        glyph = glyf[glyph_name]
        if not glyph.isComposite():
            continue
        cached = affected_cache.get(glyph_name)
        if cached is False or (cached is None and not is_affected(glyph_name, set())):
            continue
        clear_glyph_program(glyph)
        glyph.recalcBounds(glyf, boundsDone=bounds_done)
        bounds_done.add(glyph_name)
        new_lsb = glyph.xMin if hasattr(glyph, "xMin") else 0
        hmtx[glyph_name] = (hmtx[glyph_name][0], new_lsb)


def _contour_signed_area2(coords: list[Coordinate]) -> float:
    """Return twice the signed area (negative for CW, positive for CCW)."""
    n = len(coords)
    if n < 3:
        return 0.0
    area2 = 0.0
    prev_x, prev_y = coords[-1]
    for curr_x, curr_y in coords:
        area2 += prev_x * curr_y - curr_x * prev_y
        prev_x, prev_y = curr_x, curr_y
    return area2


def _outer_winding_orientation(contours: Iterable[list[Coordinate]]) -> float:
    """Return 1.0 for CW-outer (TrueType) glyphs and -1.0 for CCW-outer glyphs."""
    dominant_area2 = 0.0
    max_abs = 0.0
    for contour in contours:
        area2 = _contour_signed_area2(contour)
        abs_area2 = abs(area2)
        if abs_area2 > max_abs:
            max_abs = abs_area2
            dominant_area2 = area2
    return -1.0 if dominant_area2 > 0 else 1.0


def _array_outer_winding_orientation(arr: Any, end_pts: Iterable[int]) -> float:
    """Flat-array variant of _outer_winding_orientation."""
    dominant_area2 = 0.0
    max_abs = 0.0
    start = 0
    for end in end_pts:
        if end - start + 1 >= 3:
            area2 = 0.0
            prev_x = arr[end * 2]
            prev_y = arr[end * 2 + 1]
            for idx in range(start * 2, (end + 1) * 2, 2):
                curr_x = arr[idx]
                curr_y = arr[idx + 1]
                area2 += prev_x * curr_y - curr_x * prev_y
                prev_x, prev_y = curr_x, curr_y
            abs_area2 = abs(area2)
            if abs_area2 > max_abs:
                max_abs = abs_area2
                dominant_area2 = area2
        start = end + 1
    return -1.0 if dominant_area2 > 0 else 1.0


def _calculate_normal(
    prev_point: Coordinate,
    current: Coordinate,
    next_point: Coordinate,
    orientation: float = 1.0,
) -> Coordinate:
    """Calculate the normalized bisecting outward normal at a vertex.

    ``orientation`` is ``1.0`` for CW-outer (TrueType) glyphs and ``-1.0``
    for CCW-outer glyphs.
    """
    dx_in, dy_in = current[0] - prev_point[0], current[1] - prev_point[1]
    dx_out, dy_out = next_point[0] - current[0], next_point[1] - current[1]

    len_in = math.hypot(dx_in, dy_in)
    len_out = math.hypot(dx_out, dy_out)
    vx = 0.0
    vy = 0.0
    if len_in > 0:
        vx -= dy_in / len_in
        vy += dx_in / len_in
    if len_out > 0:
        vx -= dy_out / len_out
        vy += dx_out / len_out

    length = math.hypot(vx, vy)
    if length == 0:
        return (0.0, 0.0)
    scale = orientation / length
    return (vx * scale, vy * scale)


def _apply_smart_thicken(
    coords: list[Coordinate],
    strength: float,
    orientation: float = 1.0,
) -> list[Coordinate]:
    """
    Apply intelligent thickening to a specific contour.
    internal logic for SmartWidthThickenFilter.
    """
    n = len(coords)
    if n < 3:
        return list(coords)

    x_min = x_max = coords[0][0]
    y_min = y_max = coords[0][1]
    for x, y in coords[1:]:
        if x < x_min:
            x_min = x
        elif x > x_max:
            x_max = x
        if y < y_min:
            y_min = y
        elif y > y_max:
            y_max = y

    width = x_max - x_min
    height = y_max - y_min
    if width == 0 or height == 0:
        return list(coords)

    # Heuristic: Thicken less near the center, more near edges
    hypot = math.hypot
    max_expansion = min(width, height) * 0.3 * abs(strength) * orientation
    if strength < 0:
        max_expansion = -max_expansion
    center_x = (x_min + x_max) / 2
    center_y = (y_min + y_max) / 2
    inv_width = 1.0 / width
    inv_height = 1.0 / height

    # Bounds for clamping (prevent points from exploding too far out)
    clamp_pad_x = width * 0.1
    clamp_pad_y = height * 0.1
    c_x_min, c_x_max = x_min - clamp_pad_x, x_max + clamp_pad_x
    c_y_min, c_y_max = y_min - clamp_pad_y, y_max + clamp_pad_y

    new_coords: list[Coordinate] = []
    append = new_coords.append
    prev_x, prev_y = coords[-1]
    curr_x, curr_y = coords[0]
    for i in range(n):
        next_x, next_y = coords[i + 1] if i + 1 < n else coords[0]

        dx_in = curr_x - prev_x
        dy_in = curr_y - prev_y
        dx_out = next_x - curr_x
        dy_out = next_y - curr_y
        len_in = hypot(dx_in, dy_in)
        len_out = hypot(dx_out, dy_out)
        vx = 0.0
        vy = 0.0
        if len_in > 0:
            vx -= dy_in / len_in
            vy += dx_in / len_in
        if len_out > 0:
            vx -= dy_out / len_out
            vy += dx_out / len_out

        length = hypot(vx, vy)
        if length > 0:
            center_dist = (
                hypot((curr_x - center_x) * inv_width, (curr_y - center_y) * inv_height)
                * 2.0
            )
            factor = 1.0 - 0.5 * center_dist
            if factor > 0.0:
                scale = max_expansion * factor / length
                nx = curr_x + scale * vx
                ny = curr_y + scale * vy
            else:
                nx = curr_x
                ny = curr_y
        else:
            nx = curr_x
            ny = curr_y

        if nx < c_x_min:
            nx = c_x_min
        elif nx > c_x_max:
            nx = c_x_max
        if ny < c_y_min:
            ny = c_y_min
        elif ny > c_y_max:
            ny = c_y_max

        append((nx, ny))
        prev_x, prev_y = curr_x, curr_y
        curr_x, curr_y = next_x, next_y

    return new_coords


def _transform_simple_coordinates(
    glyph: Glyph,
    scale_x: float,
    scale_y: float,
    thicken_strength: float,
    translate_x: float,
) -> tuple[int, int, int, int]:
    """Scale, translate, thicken, round (otRound), and compute bounds in place."""
    arr = glyph.coordinates.array
    total_vals = len(arr)
    if total_vals == 0:
        return (0, 0, 0, 0)

    floor = math.floor
    do_scale = scale_x != 1.0 or scale_y != 1.0
    do_translate = translate_x != 0.0

    if do_scale and do_translate:
        for i in range(0, total_vals, 2):
            arr[i] = arr[i] * scale_x + translate_x
            arr[i + 1] *= scale_y
    elif do_scale:
        for i in range(0, total_vals, 2):
            arr[i] *= scale_x
            arr[i + 1] *= scale_y
    elif do_translate:
        for i in range(0, total_vals, 2):
            arr[i] += translate_x

    if thicken_strength != 0.0 and hasattr(glyph, "endPtsOfContours"):
        hypot = math.hypot
        neg_strength = thicken_strength < 0
        abs_strength = -thicken_strength if neg_strength else thicken_strength
        orientation = _array_outer_winding_orientation(arr, glyph.endPtsOfContours)
        start = 0
        for end in glyph.endPtsOfContours:
            n = end - start + 1
            if n < 3:
                for idx in range(start * 2, (end + 1) * 2):
                    arr[idx] = floor(arr[idx] + 0.5)
                start = end + 1
                continue

            base = start * 2
            end_val = (end + 1) * 2
            snapshot = arr[base:end_val]
            x_min = x_max = snapshot[0]
            y_min = y_max = snapshot[1]
            for j in range(2, n * 2, 2):
                x = snapshot[j]
                y = snapshot[j + 1]
                if x < x_min:
                    x_min = x
                elif x > x_max:
                    x_max = x
                if y < y_min:
                    y_min = y
                elif y > y_max:
                    y_max = y

            width = x_max - x_min
            height = y_max - y_min
            if width == 0 or height == 0:
                for idx in range(base, end_val):
                    arr[idx] = floor(arr[idx] + 0.5)
                start = end + 1
                continue

            max_expansion = min(width, height) * 0.3 * abs_strength * orientation
            if neg_strength:
                max_expansion = -max_expansion
            center_x = (x_min + x_max) / 2
            center_y = (y_min + y_max) / 2
            clamp_pad_x = width * 0.1
            clamp_pad_y = height * 0.1
            c_x_min = x_min - clamp_pad_x
            c_x_max = x_max + clamp_pad_x
            c_y_min = y_min - clamp_pad_y
            c_y_max = y_max + clamp_pad_y

            snap_len = n * 2
            prev_x = snapshot[snap_len - 2]
            prev_y = snapshot[snap_len - 1]
            curr_x = snapshot[0]
            curr_y = snapshot[1]
            out_idx = base
            for j in range(0, snap_len, 2):
                if j + 2 < snap_len:
                    next_x = snapshot[j + 2]
                    next_y = snapshot[j + 3]
                else:
                    next_x = snapshot[0]
                    next_y = snapshot[1]

                dx_in = curr_x - prev_x
                dy_in = curr_y - prev_y
                dx_out = next_x - curr_x
                dy_out = next_y - curr_y
                len_in = hypot(dx_in, dy_in)
                len_out = hypot(dx_out, dy_out)
                vx = 0.0
                vy = 0.0
                if len_in > 0:
                    vx -= dy_in / len_in
                    vy += dx_in / len_in
                if len_out > 0:
                    vx -= dy_out / len_out
                    vy += dx_out / len_out

                length = hypot(vx, vy)
                if length > 0:
                    center_dist = (
                        hypot((curr_x - center_x) / width, (curr_y - center_y) / height)
                        * 2.0
                    )
                    factor = 1.0 - 0.5 * center_dist
                    if factor > 0.0:
                        expansion = max_expansion * factor
                        nx = curr_x + expansion * (vx / length)
                        ny = curr_y + expansion * (vy / length)
                    else:
                        nx = curr_x
                        ny = curr_y
                else:
                    nx = curr_x
                    ny = curr_y

                if nx < c_x_min:
                    nx = c_x_min
                elif nx > c_x_max:
                    nx = c_x_max
                if ny < c_y_min:
                    ny = c_y_min
                elif ny > c_y_max:
                    ny = c_y_max

                arr[out_idx] = floor(nx + 0.5)
                arr[out_idx + 1] = floor(ny + 0.5)
                out_idx += 2
                prev_x, prev_y = curr_x, curr_y
                curr_x, curr_y = next_x, next_y

            start = end + 1
    else:
        for i in range(total_vals):
            arr[i] = floor(arr[i] + 0.5)

    bx_min = bx_max = int(arr[0])
    by_min = by_max = int(arr[1])
    for i in range(2, total_vals, 2):
        ix = int(arr[i])
        iy = int(arr[i + 1])
        if ix < bx_min:
            bx_min = ix
        elif ix > bx_max:
            bx_max = ix
        if iy < by_min:
            by_min = iy
        elif iy > by_max:
            by_max = iy
    return (bx_min, by_min, bx_max, by_max)


def _process_glyph_geometry(
    glyph: Glyph,
    glyf_table: Any,
    scale_x: float,
    scale_y: float,
    thicken_strength: float = 0.0,
    translate_x: float = 0.0,
    *,
    recalc_composite_bounds: bool = True,
) -> int:
    """
    Shared core logic to transform a glyph.
    Handles scaling, composite offsets, thickening, and centering.

    Returns:
        The new Left Side Bearing (LSB) or xMin.
    """
    if (
        scale_x == 1.0
        and scale_y == 1.0
        and translate_x == 0.0
        and thicken_strength == 0.0
    ):
        return glyph.xMin if hasattr(glyph, "xMin") else 0

    # 1. Handle Composite Glyphs (References to other glyphs)
    if glyph.isComposite():
        for component in glyph.components:
            # Scale the offset position
            if hasattr(component, "x"):
                component.x = round(component.x * scale_x)
            if hasattr(component, "y"):
                component.y = round(component.y * scale_y)

        clear_glyph_program(glyph)
        if recalc_composite_bounds:
            glyph.recalcBounds(glyf_table)
        return glyph.xMin if hasattr(glyph, "xMin") else 0

    # 2. Handle Empty Glyphs (Space, etc)
    if glyph.numberOfContours == 0:
        return 0

    # 3. Handle Simple Glyphs (Scale, translate, thicken, round, and compute bounds)
    x_min, y_min, x_max, y_max = _transform_simple_coordinates(
        glyph,
        scale_x=scale_x,
        scale_y=scale_y,
        thicken_strength=thicken_strength,
        translate_x=translate_x,
    )
    glyph.xMin = x_min
    glyph.yMin = y_min
    glyph.xMax = x_max
    glyph.yMax = y_max
    clear_glyph_program(glyph)

    return x_min


def _change_glyph_width(
    glyf: Any,
    hmtx: Any,
    glyph_name: str,
    params: GlyphWidthScaleParams,
    *,
    recalc_composite_bounds: bool = True,
    metrics: tuple[int, int] | None = None,
) -> bool:
    """
    Global font resizer. Scales target glyphs horizontally and applies
    smart thickening to counteract the "squashed" look.
    """
    if glyph_name not in glyf:
        return False

    # Update Metrics (hmtx)
    old_width, old_lsb = metrics if metrics is not None else hmtx[glyph_name]

    if old_width == params.match_width:
        if (
            params.scale_x == 1.0
            and params.scale_y == 1.0
            and params.translate_x == 0.0
            and params.target_width == old_width
        ):
            return False
        new_width = params.target_width
    elif old_width == 0:
        if params.scale_x == 1.0 and params.scale_y == 1.0:
            return False
        glyph = glyf[glyph_name]
        # Scale zero-width combining marks, keep width at 0
        new_lsb = _process_glyph_geometry(
            glyph=glyph,
            glyf_table=glyf,
            scale_x=params.scale_x,
            scale_y=params.scale_y,
            thicken_strength=0.0,
            translate_x=0.0,
            recalc_composite_bounds=recalc_composite_bounds,
        )
        hmtx[glyph_name] = (0, new_lsb)
        return True
    else:
        return False

    glyph = glyf[glyph_name]
    # Update Glyph Geometry
    new_lsb = _process_glyph_geometry(
        glyph=glyph,
        glyf_table=glyf,
        scale_x=params.scale_x,
        scale_y=params.scale_y,
        # Heuristic: If we compress the font horizontally (scale_x < 1 without
        # uniform Y scaling), lines get thin. Add weight back based on squeeze.
        thicken_strength=(1 - params.scale_x) / 3 if params.apply_thicken else 0.0,
        translate_x=params.translate_x,
        recalc_composite_bounds=recalc_composite_bounds,
    )

    # If the glyph was empty, new_lsb comes from scaling the old lsb
    if glyph.numberOfContours == 0:
        final_lsb = round(old_lsb * params.scale_x)
    else:
        final_lsb = new_lsb

    hmtx[glyph_name] = (new_width, final_lsb)
    return True


def smart_change_width(
    font: TTFont,
    target_width: int,
    original_ref_width: int,
    also_scale_y: bool = False,
    scale_zero_width: bool = True,
    target_glyphs: Collection[str] | None = None,
) -> None:
    """
    Global font resizer. Scales all glyphs horizontally and applies
    smart thickening to counteract the "squashed" look.

    For non-CN glyphs in the build process.
    """
    if original_ref_width <= 0:
        raise ValueError("Original reference width must be positive")
    if target_width <= 0:
        raise ValueError("Target width must be positive")
    if target_width == original_ref_width:
        return
    if target_glyphs is not None and not target_glyphs:
        return
    _reject_non_identity_transform_on_composite_hinted_font(font)

    hmtx: Any = font["hmtx"]
    hmtx_metrics = hmtx.metrics
    glyf: Any = font["glyf"]

    scale_factor = target_width / original_ref_width
    params = GlyphWidthScaleParams(
        scale_x=scale_factor,
        scale_y=scale_factor if also_scale_y else 1.0,
        match_width=original_ref_width,
        target_width=target_width,
        apply_thicken=not also_scale_y,
    )
    glyph_order = font.getGlyphOrder()
    if target_glyphs is None:
        candidates: Iterable[str] = glyph_order
    else:
        target_set = (
            target_glyphs
            if isinstance(target_glyphs, (set, frozenset))
            else set(target_glyphs)
        )
        candidates = (
            target_set
            if len(target_set) * 2 < len(glyph_order)
            else (name for name in glyph_order if name in target_set)
        )

    modified_glyphs: set[str] = set()
    for glyph_name in candidates:
        metrics = hmtx_metrics.get(glyph_name)
        if metrics is None:
            continue
        if not scale_zero_width and metrics[0] == 0:
            continue
        if _change_glyph_width(
            glyf=glyf,
            hmtx=hmtx,
            glyph_name=glyph_name,
            params=params,
            recalc_composite_bounds=False,
            metrics=metrics,
        ):
            modified_glyphs.add(glyph_name)

    _recalculate_composite_metrics(glyf, hmtx, glyph_order, modified_glyphs)
    update_advance_width_max(font, hmtx)


class SmartWidthThickenFilter(BaseFilter):
    """Apply Maple's width-aware thickening after outline conversion."""

    _args = ("target_width", "original_ref_width")

    def start(self) -> None:
        if self.options.original_ref_width <= 0:
            raise ValueError("Original reference width must be positive")
        if self.options.target_width <= 0:
            raise ValueError("Target width must be positive")
        self._strength = (
            1 - self.options.target_width / self.options.original_ref_width
        ) / 3

    def filter(self, glyph: Any) -> bool:
        if glyph.width != self.options.target_width or not len(glyph):
            return False

        contours = [[(point.x, point.y) for point in contour] for contour in glyph]
        orientation = _outer_winding_orientation(contours)
        for contour, coords in zip(glyph, contours, strict=True):
            transformed = _apply_smart_thicken(
                coords,
                self._strength,
                orientation=orientation,
            )
            for point, (x, y) in zip(contour, transformed, strict=True):
                point.x = x
                point.y = y
        return True


def scale_ufo_width(
    font: UFOFont,
    target_width: int,
    original_ref_width: int,
) -> None:
    """Scale UFO geometry without changing cross-master contour compatibility."""
    if original_ref_width <= 0:
        raise ValueError("Original reference width must be positive")
    if target_width <= 0:
        raise ValueError("Target width must be positive")
    if target_width == original_ref_width:
        return

    scale_x = target_width / original_ref_width

    # The caret follows the same horizontal transform as the master outlines.
    info = font.info
    if info.italicAngle:
        slant = math.tan(math.radians(-info.italicAngle)) * scale_x
        info.italicAngle = -math.degrees(math.atan(slant))
        if info.openTypeHheaCaretSlopeRise:
            info.openTypeHheaCaretSlopeRun = otRound(
                slant * info.openTypeHheaCaretSlopeRise
            )

    scaled_glyph_names = {
        glyph.name
        for glyph in font
        if glyph.name is not None and glyph.width in {0, original_ref_width}
    }

    for glyph in font:
        if glyph.width not in {0, original_ref_width}:
            continue

        for contour in glyph:
            for point in contour:
                point.x *= scale_x

        for component in glyph.components:
            transform = component.transformation
            if component.baseGlyph in scaled_glyph_names:
                component.transformation = Transform(
                    transform.xx,
                    transform.xy / scale_x,
                    transform.yx * scale_x,
                    transform.yy,
                    transform.dx * scale_x,
                    transform.dy,
                )
            else:
                component.transformation = Transform(
                    transform.xx,
                    transform.xy,
                    transform.yx,
                    transform.yy,
                    transform.dx * scale_x,
                    transform.dy,
                )

        for anchor in glyph.anchors:
            anchor.x *= scale_x

        if glyph.width == original_ref_width:
            glyph.width = target_width
