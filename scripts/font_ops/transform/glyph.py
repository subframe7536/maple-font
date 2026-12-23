from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Transform
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from ufo2ft.filters import BaseFilter

from scripts.font_ops.hinting import has_ttfautohint_composite_bookkeeping

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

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
        elif glyph.numberOfContours > 0:
            glyph.coordinates.translate((shift_x, 0))
            glyph.coordinates.toInt()
            glyph.recalcBounds(glyf)

        hmtx.metrics[glyph_name] = (target_width, lsb + shift_x)

    for glyph_name in target_widths:
        glyph = glyf[glyph_name]
        if glyph.isComposite():
            glyph.recalcBounds(glyf)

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
        if not glyph.isComposite() or not is_affected(glyph_name, set()):
            continue
        clear_glyph_program(glyph)
        glyph.recalcBounds(glyf, boundsDone=bounds_done)
        bounds_done.add(glyph_name)
        new_lsb = glyph.xMin if hasattr(glyph, "xMin") else 0
        hmtx[glyph_name] = (hmtx[glyph_name][0], new_lsb)


def _calculate_normal(
    prev_point: Coordinate, current: Coordinate, next_point: Coordinate
) -> Coordinate:
    """Calculate the normalized miter vector (bisecting normal) at a vertex."""
    # Input vectors
    dx_in, dy_in = current[0] - prev_point[0], current[1] - prev_point[1]
    dx_out, dy_out = next_point[0] - current[0], next_point[1] - current[1]

    # Perpendicular normals (rotated 90 degrees counter-clockwise)
    nx_in, ny_in = -dy_in, dx_in
    nx_out, ny_out = -dy_out, dx_out

    # Average vector
    vx, vy = (nx_in + nx_out) / 2, (ny_in + ny_out) / 2

    # Normalize using hypot (faster/cleaner than sqrt(x**2 + y**2))
    length = math.hypot(vx, vy)

    return (vx / length, vy / length) if length > 0 else (0.0, 0.0)


def _apply_smart_thicken(coords: list[Coordinate], strength: float) -> list[Coordinate]:
    """
    Apply intelligent thickening to a specific contour.
    internal logic for _process_glyph_geometry.
    """
    n = len(coords)
    if n < 3:
        return list(coords)

    # Calculate bounds for this specific contour to determine relative thickness
    x_vals = [p[0] for p in coords]
    y_vals = [p[1] for p in coords]
    x_min, x_max = min(x_vals), max(x_vals)
    y_min, y_max = min(y_vals), max(y_vals)
    width, height = x_max - x_min, y_max - y_min

    if width == 0 or height == 0:
        return list(coords)

    # Heuristic: Thicken less near the center, more near edges
    max_expansion = min(width, height) * 0.3 * abs(strength)
    center_x, center_y = (x_min + x_max) / 2, (y_min + y_max) / 2

    # Bounds for clamping (prevent points from exploding too far out)
    clamp_pad_x, clamp_pad_y = width * 0.1, height * 0.1
    c_x_min, c_x_max = x_min - clamp_pad_x, x_max + clamp_pad_x
    c_y_min, c_y_max = y_min - clamp_pad_y, y_max + clamp_pad_y

    new_coords = []

    f_coords = list(coords)

    for i in range(n):
        prev_p = f_coords[i - 1]
        curr_p = f_coords[i]
        next_p = f_coords[(i + 1) % n]

        normal = _calculate_normal(prev_p, curr_p, next_p)

        # Distance from center factor (0.0 at center, 1.0 at edge ellipse)
        # Using simple ellipse distance approximation
        dx_norm = (curr_p[0] - center_x) / width
        dy_norm = (curr_p[1] - center_y) / height
        # Note: 2.0 factor because width is diameter, we want radius distance
        center_dist = math.hypot(dx_norm, dy_norm) * 2.0

        # Expansion fades out towards the center
        expansion = max_expansion * max(0.0, (1.0 - 0.5 * center_dist))
        if strength < 0:
            expansion = -expansion

        # Apply
        nx = curr_p[0] + expansion * normal[0]
        ny = curr_p[1] + expansion * normal[1]

        # Clamp
        nx = max(c_x_min, min(c_x_max, nx))
        ny = max(c_y_min, min(c_y_max, ny))

        new_coords.append((nx, ny))

    return new_coords


def _process_glyph_geometry(
    glyph: Glyph,
    glyf_table: Any,
    scale_x: float,
    scale_y: float,
    thicken_strength: float = 0.0,
    translate_x: float = 0.0,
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
        # Composites need bounds recalc after component shift
        glyph.recalcBounds(glyf_table)
        return glyph.xMin if hasattr(glyph, "xMin") else 0

    # 2. Handle Empty Glyphs (Space, etc)
    if glyph.numberOfContours == 0:
        return 0

    # 3. Handle Simple Glyphs (Coordinate scaling)
    # Scale in-place
    glyph.coordinates.scale((scale_x, scale_y))

    if translate_x != 0:
        glyph.coordinates.translate((translate_x, 0))

    # 4. Apply Smart Thickening (if requested)
    # We only thicken if scaling down usually, or explicit request
    if thicken_strength != 0 and hasattr(glyph, "endPtsOfContours"):
        new_coords = []
        start = 0

        # Iterate over contours defined by endpoints
        for end in glyph.endPtsOfContours:
            contour: Any = glyph.coordinates[start : end + 1]
            # Process contour
            thickened = _apply_smart_thicken(contour, thicken_strength)
            new_coords.extend(thickened)
            start = end + 1

        # Write back to glyph
        glyph.coordinates = GlyphCoordinates(new_coords)

    # 6. Final cleanup
    glyph.coordinates.toInt()  # Ensure integer coordinates for TTF
    glyph.recalcBounds(glyf_table)
    clear_glyph_program(glyph)

    return glyph.xMin


def _change_glyph_width(
    glyf: Any,
    hmtx: Any,
    glyph_name: str,
    params: GlyphWidthScaleParams,
) -> bool:
    """
    Global font resizer. Scales target glyphs horizontally and applies
    smart thickening to counteract the "squashed" look.
    """
    if glyph_name not in glyf:
        return False

    # Update Metrics (hmtx)
    old_width, old_lsb = hmtx[glyph_name]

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
        # Scale zero-width combining marks, keep width at 0
        new_lsb = _process_glyph_geometry(
            glyph=glyf[glyph_name],
            glyf_table=glyf,
            scale_x=params.scale_x,
            scale_y=params.scale_y,
            thicken_strength=0.0,
            translate_x=0.0,
        )
        hmtx[glyph_name] = (0, new_lsb)
        return True
    else:
        return False

    # Update Glyph Geometry
    new_lsb = _process_glyph_geometry(
        glyph=glyf[glyph_name],
        glyf_table=glyf,
        scale_x=params.scale_x,
        scale_y=params.scale_y,
        # Heuristic: If we compress the font (scale < 1), lines get thin.
        # We add weight back based on how much we squeezed.
        thicken_strength=(1 - params.scale_x) / 3,
        translate_x=params.translate_x,
    )

    # If the glyph was empty or composite, new_lsb comes from calculation
    # or scaling the old lsb
    if glyf[glyph_name].numberOfContours == 0 and not glyf[glyph_name].isComposite():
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
    if target_width != original_ref_width:
        _reject_non_identity_transform_on_composite_hinted_font(font)

    hmtx: Any = font["hmtx"]
    glyf: Any = font["glyf"]

    scale_factor = target_width / original_ref_width
    params = GlyphWidthScaleParams(
        scale_x=scale_factor,
        scale_y=scale_factor if also_scale_y else 1.0,
        match_width=original_ref_width,
        target_width=target_width,
    )
    glyph_order = font.getGlyphOrder()
    modified_glyphs: set[str] = set()

    for glyph_name in glyph_order:
        if target_glyphs is not None and glyph_name not in target_glyphs:
            continue
        if not scale_zero_width and hmtx[glyph_name][0] == 0:
            continue
        if _change_glyph_width(
            glyf=glyf,
            hmtx=hmtx,
            glyph_name=glyph_name,
            params=params,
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

        for contour in glyph:
            transformed = _apply_smart_thicken(
                [(point.x, point.y) for point in contour],
                self._strength,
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

    for glyph in font:
        if glyph.width not in {0, original_ref_width}:
            continue

        for contour in glyph:
            for point in contour:
                point.x *= scale_x

        for component in glyph.components:
            transform = component.transformation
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
