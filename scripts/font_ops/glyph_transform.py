from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fontTools.misc.transform import Transform
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from ufo2ft.filters import BaseFilter

from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

    from ufoLib2 import Font as UFOFont

    from scripts.font_ops.fonttools import TTFont

# Type aliases
Coordinate = tuple[float, float]

_FULLWIDTH_PUNCTUATION_RANGES: tuple[tuple[int, int], ...] = (
    (0x3000, 0x303F),  # CJK Symbols and Punctuation
    (0xFF01, 0xFF0F),  # Fullwidth ASCII Punctuation (! to /)
    (0xFF1A, 0xFF20),  # Fullwidth ASCII Punctuation (: to @)
    (0xFF3B, 0xFF40),  # Fullwidth ASCII Punctuation ([ to `)
    (0xFF5B, 0xFF60),  # Fullwidth ASCII Punctuation ({ to ｠)
    (0x2014, 0x2014),  # Em Dash (when fullwidth via cv98 freeze)
    (0x2018, 0x2019),  # Single Quotes (when fullwidth via cv96 freeze)
    (0x201C, 0x201D),  # Double Quotes (when fullwidth via cv96 freeze)
    (0x2026, 0x2026),  # Horizontal Ellipsis (when fullwidth via cv97 freeze)
)

_FALLBACK_FULLWIDTH_PUNCTUATION_GLYPHS: frozenset[str] = frozenset(
    {
        "ellipsis.full",
        "emdash.full",
        "quotedblleft.full",
        "quotedblright.full",
        "quoteleft.full",
        "quoteright.full",
        "uni3001.tw",
        "uni3002.tw",
        "uniFF01.tw",
        "uniFF0C.tw",
        "uniFF1A.tw",
        "uniFF1B.tw",
        "uniFF1F.tw",
    }
)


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

    for glyph_name, target_width in target_widths.items():
        glyph = glyf[glyph_name]
        advance, lsb = hmtx.metrics[glyph_name]
        shift_x = round((target_width - advance) / 2)

        if glyph.isComposite():
            for component in glyph.components:
                if component.glyphName in target_widths:
                    continue
                if not hasattr(component, "x"):
                    raise ValueError(
                        "Cannot adjust point-aligned composite side bearings: "
                        f"{glyph_name}"
                    )
                component.x += shift_x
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


def _clear_glyph_program(glyph: Glyph) -> None:
    program = getattr(glyph, "program", None)
    if program is not None and program.getBytecode():
        glyph.program = ttProgram.Program()


def _reject_non_identity_transform_on_composite_hinted_font(font: TTFont) -> None:
    from scripts.font_ops.hinting import has_ttfautohint_composite_bookkeeping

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
        _clear_glyph_program(glyph)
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

        _clear_glyph_program(glyph)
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
    _clear_glyph_program(glyph)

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


def _is_fullwidth_punctuation_codepoint(codepoint: int) -> bool:
    return any(
        start <= codepoint <= end for start, end in _FULLWIDTH_PUNCTUATION_RANGES
    )


def _collect_fullwidth_punctuation_glyphs(font: TTFont) -> set[str]:
    cmap_punctuation_glyphs: set[str] = set()
    if "cmap" in font:
        best_cmap = font.getBestCmap() or {}
        for codepoint, glyph_name in best_cmap.items():
            if _is_fullwidth_punctuation_codepoint(codepoint):
                cmap_punctuation_glyphs.add(glyph_name)

    punctuation_glyphs = set(cmap_punctuation_glyphs)
    punctuation_glyphs.update(_FALLBACK_FULLWIDTH_PUNCTUATION_GLYPHS)
    for glyph_name in font.getGlyphOrder():
        if "." in glyph_name and not glyph_name.startswith("."):
            base_name = glyph_name.split(".", 1)[0]
            if base_name in cmap_punctuation_glyphs:
                punctuation_glyphs.add(glyph_name)
    return punctuation_glyphs


def _has_unsafe_cjk_component(glyph: Glyph) -> bool:
    """Return True if any component uses point attachment or a non-identity matrix."""
    for component in glyph.components:
        if not hasattr(component, "x") or not hasattr(component, "y"):
            return True
        transform = getattr(component, "transform", None)
        if transform is not None:
            (xx, xy), (yx, yy) = transform
            if (xx, xy, yx, yy) != (1, 0, 0, 1):
                return True
    return False


def _decompose_glyf_composite(glyf: Any, glyph_name: str) -> Glyph:
    coords, end_pts, flags = glyf[glyph_name].getCoordinates(glyf)
    decomposed = Glyph()
    decomposed.numberOfContours = len(end_pts)
    decomposed.coordinates = coords.copy()
    decomposed.coordinates.toInt()
    decomposed.endPtsOfContours = list(end_pts)
    decomposed.flags = bytearray(flags)
    decomposed.program = ttProgram.Program()
    return decomposed


def _decompose_mismatched_cjk_composites(
    glyf: Any,
    hmtx: Any,
    glyph_order: Iterable[str],
    match_width: int,
    default_target_width: int,
    glyph_target_widths: Mapping[str, int] | None,
    scale_factor: tuple[float, float],
    punctuation_factor: tuple[float, float],
    punctuation_glyphs: set[str],
    special_names: set[str],
) -> set[str]:
    metrics = hmtx.metrics

    def glyph_transform(name: str) -> tuple[tuple[float, float], float, int | None]:
        if name not in metrics:
            return (1.0, 1.0), 0.0, None
        width, _ = metrics[name]
        if width not in (0, match_width):
            return (1.0, 1.0), 0.0, width
        scale = punctuation_factor if name in punctuation_glyphs else scale_factor
        if width == 0:
            return scale, 0.0, 0
        target_w = (
            glyph_target_widths.get(name, default_target_width)
            if glyph_target_widths
            else default_target_width
        )
        return scale, (target_w - round(width * scale[0])) / 2, width

    def needs_decomposition(glyph_name: str) -> bool:
        glyph = glyf[glyph_name]
        if _has_unsafe_cjk_component(glyph):
            return True
        target_scale, target_delta, _ = glyph_transform(glyph_name)
        stack = [comp.glyphName for comp in glyph.components]
        visited: set[str] = {glyph_name}
        while stack:
            base_name = stack.pop()
            if base_name in visited or base_name not in glyf:
                continue
            visited.add(base_name)
            if base_name in special_names:
                return True
            base_scale, base_delta, base_width = glyph_transform(base_name)
            if base_scale != target_scale:
                return True
            if base_width == match_width and base_delta != target_delta:
                return True
            base_glyph = glyf[base_name]
            if base_glyph.isComposite():
                stack.extend(comp.glyphName for comp in base_glyph.components)
        return False

    decomposed_glyphs: dict[str, Glyph] = {}
    for glyph_name in glyph_order:
        if glyph_name not in glyf:
            continue
        glyph = glyf[glyph_name]
        if not glyph.isComposite():
            continue
        width, _ = hmtx[glyph_name]
        if width not in (0, match_width):
            continue
        if glyph_name not in special_names and not needs_decomposition(glyph_name):
            continue
        decomposed_glyphs[glyph_name] = _decompose_glyf_composite(glyf, glyph_name)

    for glyph_name, decomposed in decomposed_glyphs.items():
        decomposed.recalcBounds(glyf)
        glyf[glyph_name] = decomposed
    return set(decomposed_glyphs)


def change_glyph_width_or_scale(
    font: TTFont,
    match_width: int,
    target_width: int,
    scale_factor: tuple[float, float],
    special_names: list[str] | None = None,
    scale_punctuation_factor: tuple[float, float] | None = None,
    glyph_target_widths: Mapping[str, int] | None = None,
):
    """
    Adjusts the width or scales the glyphs in a font based on the specified parameters.

    This function modifies the glyphs in the given font by either changing their width
    or scaling their coordinates. It also updates the horizontal metrics and bounding
    box values accordingly.

    For CN glyphs in the build process.

    Args:
        font (TTFont): The font object to be modified.
        match_width (int): The width of glyphs to match for modification.
        target_width (int): The new width to set for matching glyphs.
        scale_factor (tuple[float, float]): A tuple containing the scaling factors for
            width and height (scale_w, scale_h).
        special_names (list[str], optional): A list of glyph names that require special
            handling instead of trim whitespace only. Defaults to an empty list.
        scale_punctuation_factor (tuple[float, float] | None, optional): A tuple
            containing the scaling factors for fullwidth punctuation glyphs
            (scale_w, scale_h). Defaults to None (use `scale_factor`).

    Notes:
        - Glyphs with a width that does not match `match_width` are skipped.
        - Glyphs with zero contours are only updated in the horizontal metrics.
        - The scaling and translation are applied to the glyph coordinates, and the
          bounding box values are recalculated.
    """
    special_names = special_names or []
    resolved_punctuation_factor = (
        scale_punctuation_factor
        if scale_punctuation_factor is not None
        else scale_factor
    )
    use_separate_punctuation_scale = resolved_punctuation_factor != scale_factor
    punctuation_glyphs = (
        _collect_fullwidth_punctuation_glyphs(font)
        if use_separate_punctuation_scale
        else set()
    )

    glyf: Any = font["glyf"]
    hmtx: Any = font["hmtx"]
    glyph_order = font.getGlyphOrder()
    special_name_set = set(special_names)
    has_special_quote_translation = any(
        glyph_name in glyf
        and glyph_name in hmtx.metrics
        and hmtx[glyph_name][0] == match_width
        and _special_cjk_translate_x(glyph_name, target_width) != 0.0
        for glyph_name in special_name_set
    )
    modified_glyphs: set[str] = set()
    if (
        use_separate_punctuation_scale
        or glyph_target_widths
        or scale_factor != (1.0, 1.0)
        or target_width != match_width
        or has_special_quote_translation
    ):
        _reject_non_identity_transform_on_composite_hinted_font(font)
        modified_glyphs.update(
            _decompose_mismatched_cjk_composites(
                glyf=glyf,
                hmtx=hmtx,
                glyph_order=glyph_order,
                match_width=match_width,
                default_target_width=target_width,
                glyph_target_widths=glyph_target_widths,
                scale_factor=scale_factor,
                punctuation_factor=resolved_punctuation_factor,
                punctuation_glyphs=punctuation_glyphs,
                special_names=special_name_set,
            )
        )
    shifted_glyphs = {
        name
        for name in glyph_order
        if name not in special_name_set
        and name in glyf
        and hmtx[name][0] == match_width
    }
    cjk_count = 0
    punctuation_count = 0
    for glyph_name in glyph_order:
        active_target_width = (
            glyph_target_widths.get(glyph_name, target_width)
            if glyph_target_widths
            else target_width
        )
        if glyph_name in special_name_set:
            if _change_special_cjk_glyph(
                glyf,
                hmtx,
                glyph_name,
                active_target_width / match_width,
                match_width,
                active_target_width,
            ):
                modified_glyphs.add(glyph_name)
            continue

        is_punctuation = glyph_name in punctuation_glyphs
        active_scale_factor = (
            resolved_punctuation_factor if is_punctuation else scale_factor
        )
        glyph = glyf[glyph_name]
        width, lsb = hmtx[glyph_name]
        if width == 0:
            if active_scale_factor != (1.0, 1.0):
                _scale_zero_width_cjk_glyph(
                    glyph, glyf, hmtx, glyph_name, active_scale_factor
                )
                modified_glyphs.add(glyph_name)
            continue
        if width != match_width:
            continue
        if glyph.numberOfContours == 0:
            hmtx[glyph_name] = (active_target_width, lsb)
            continue
        if _scale_simple_cjk_glyph(
            glyph,
            hmtx,
            glyph_name,
            active_scale_factor,
            active_target_width,
            shifted_glyphs,
        ):
            modified_glyphs.add(glyph_name)
        if is_punctuation:
            punctuation_count += 1
        else:
            cjk_count += 1

    _recalculate_composite_metrics(glyf, hmtx, glyph_order, modified_glyphs)
    update_advance_width_max(font, hmtx)
    if use_separate_punctuation_scale and (cjk_count > 0 or punctuation_count > 0):
        logger.debug(
            "Scaled %d CJK glyphs and %d fullwidth punctuation glyphs",
            cjk_count,
            punctuation_count,
        )


def _special_cjk_translate_x(glyph_name: str, target_width: int) -> float:
    if "quote" in glyph_name:
        if "right" in glyph_name:
            return target_width * 0.15
        if "left" in glyph_name:
            return target_width * -0.15
    return 0.0


def _change_special_cjk_glyph(
    glyf: Any,
    hmtx: Any,
    glyph_name: str,
    factor: float,
    match_width: int,
    target_width: int,
) -> bool:
    translate_x = _special_cjk_translate_x(glyph_name, target_width)
    return _change_glyph_width(
        glyf=glyf,
        hmtx=hmtx,
        glyph_name=glyph_name,
        params=GlyphWidthScaleParams(
            scale_x=factor,
            scale_y=1.0,
            match_width=match_width,
            target_width=target_width,
            translate_x=translate_x,
        ),
    )


def _scale_zero_width_cjk_glyph(
    glyph: Glyph,
    glyf: Any,
    hmtx: Any,
    glyph_name: str,
    scale_factor: tuple[float, float],
) -> None:
    scale_w, scale_h = scale_factor
    _process_glyph_geometry(
        glyph=glyph,
        glyf_table=glyf,
        scale_x=scale_w,
        scale_y=scale_h,
        thicken_strength=0.0,
    )
    _, lsb = hmtx[glyph_name]
    new_lsb = glyph.xMin if hasattr(glyph, "xMin") else lsb
    hmtx[glyph_name] = (0, new_lsb)


def _scale_simple_cjk_glyph(
    glyph: Glyph,
    hmtx: Any,
    glyph_name: str,
    scale_factor: tuple[float, float],
    target_width: int,
    shifted_glyphs: Collection[str] = (),
) -> bool:
    width, lsb = hmtx[glyph_name]
    scale_w, scale_h = scale_factor
    delta = (target_width - round(width * scale_w)) / 2
    if scale_w == 1.0 and scale_h == 1.0 and delta == 0.0:
        return False
    if glyph.isComposite():
        # Components in shifted_glyphs already received the same delta shift;
        # only unshifted components need delta added to their offset.
        for component in glyph.components:
            component_delta = 0.0 if component.glyphName in shifted_glyphs else delta
            if hasattr(component, "x"):
                component.x = round(component.x * scale_w + component_delta)
            if hasattr(component, "y"):
                component.y = round(component.y * scale_h)
        _clear_glyph_program(glyph)
        hmtx[glyph_name] = (target_width, lsb)
        return True
    glyph.coordinates.scale((scale_w, scale_h))
    glyph.coordinates.translate((delta, 0))
    glyph.coordinates.toInt()
    glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax = glyph.coordinates.calcIntBounds()
    _clear_glyph_program(glyph)
    hmtx[glyph_name] = (target_width, glyph.xMin)
    return True
