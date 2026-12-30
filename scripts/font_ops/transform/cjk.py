from __future__ import annotations

import json
from functools import cache
from io import BytesIO
from typing import TYPE_CHECKING, Any

from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import Glyph

from scripts.font_ops.fonttools import TTFont
from scripts.font_ops.transform.glyph import (
    GlyphWidthScaleParams,
    _change_glyph_width,
    _process_glyph_geometry,
    _recalculate_composite_metrics,
    _reject_non_identity_transform_on_composite_hinted_font,
    clear_glyph_program,
    update_advance_width_max,
)
from scripts.utils.logging import logger
from scripts.utils.native import load_native_module

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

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


def decompose_glyf_composite(
    glyf: Any, glyph_name: str, *, round_coordinates: bool = True
) -> Glyph:
    coords, end_pts, flags = glyf[glyph_name].getCoordinates(glyf)
    decomposed = Glyph()
    decomposed.numberOfContours = len(end_pts)
    decomposed.coordinates = coords.copy()
    if round_coordinates:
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
) -> None:
    metrics = hmtx.metrics

    @cache
    def glyph_transform(name: str) -> tuple[tuple[float, float], float, int | None]:
        if name not in metrics:
            return (1.0, 1.0), 0.0, None
        width, _ = metrics[name]
        if width not in (0, match_width):
            return (1.0, 1.0), 0.0, width
        target_w = (
            glyph_target_widths.get(name, default_target_width)
            if glyph_target_widths
            else default_target_width
        )
        if name in special_names:
            return (
                (target_w / match_width, 1.0),
                _special_cjk_translate_x(name, target_w)
                if width == match_width
                else 0.0,
                width,
            )
        scale = punctuation_factor if name in punctuation_glyphs else scale_factor
        if width == 0:
            return scale, 0.0, 0
        return scale, (target_w - round(width * scale[0])) / 2, width

    def needs_decomposition(glyph_name: str) -> bool:
        glyph = glyf[glyph_name]
        target_scale, target_delta, width = glyph_transform(glyph_name)
        selected = width in (0, match_width)
        if selected and (
            glyph_name in special_names or _has_unsafe_cjk_component(glyph)
        ):
            return True
        # Each child is isolated from incompatible descendants before any outlines
        # change, so its own transform describes the entire subtree.
        for component in glyph.components:
            base = component.glyphName
            base_scale, base_delta, base_width = glyph_transform(base)
            if (selected and base in special_names) or base_scale != target_scale:
                return True
            if base_width == match_width and base_delta != target_delta:
                return True
        return False

    decomposed_glyphs: dict[str, Glyph] = {}
    for glyph_name in glyph_order:
        if glyph_name not in glyf:
            continue
        glyph = glyf[glyph_name]
        if not glyph.isComposite():
            continue
        if not needs_decomposition(glyph_name):
            continue
        decomposed_glyphs[glyph_name] = decompose_glyf_composite(glyf, glyph_name)

    for glyph_name, decomposed in decomposed_glyphs.items():
        decomposed.recalcBounds(glyf)
        glyf[glyph_name] = decomposed


def build_cjk_transform_config(
    match_width: int,
    target_width: int,
    scale_factor: tuple[float, float],
    special_names: list[str] | None = None,
    scale_punctuation_factor: tuple[float, float] | None = None,
    glyph_target_widths: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Serialize CJK width/scale transform options for ``maple_font_native``."""
    return {
        "match_width": match_width,
        "target_width": target_width,
        "scale_factor": [scale_factor[0], scale_factor[1]],
        "scale_punctuation_factor": (
            [scale_punctuation_factor[0], scale_punctuation_factor[1]]
            if scale_punctuation_factor is not None
            else None
        ),
        "special_names": list(special_names) if special_names else [],
        "glyph_target_widths": dict(glyph_target_widths) if glyph_target_widths else {},
    }


def _try_native_change_glyph_width_or_scale(
    font: TTFont,
    match_width: int,
    target_width: int,
    scale_factor: tuple[float, float],
    special_names: list[str] | None,
    scale_punctuation_factor: tuple[float, float] | None,
    glyph_target_widths: Mapping[str, int] | None,
) -> bool:
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(native, "change_glyph_width_or_scale"):
        return False
    buf = BytesIO()
    font.save(buf)
    config_json = json.dumps(
        build_cjk_transform_config(
            match_width=match_width,
            target_width=target_width,
            scale_factor=scale_factor,
            special_names=special_names,
            scale_punctuation_factor=scale_punctuation_factor,
            glyph_target_widths=glyph_target_widths,
        )
    )
    out_bytes = native.change_glyph_width_or_scale(buf.getvalue(), config_json)
    with TTFont(BytesIO(out_bytes), recalcTimestamp=False) as updated:
        for tag in ("glyf", "loca", "hmtx", "hhea"):
            if tag in updated:
                font[tag] = updated[tag]
    return True


def change_glyph_width_or_scale(
    font: TTFont,
    match_width: int,
    target_width: int,
    scale_factor: tuple[float, float],
    special_names: list[str] | None = None,
    scale_punctuation_factor: tuple[float, float] | None = None,
    glyph_target_widths: Mapping[str, int] | None = None,
):
    """Adjusts the width or scales CJK glyphs based on the specified parameters."""
    if "gvar" in font:
        raise ValueError(
            "instantiate the variable font before applying CJK width transforms"
        )
    if _try_native_change_glyph_width_or_scale(
        font,
        match_width,
        target_width,
        scale_factor,
        special_names,
        scale_punctuation_factor,
        glyph_target_widths,
    ):
        return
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
    hmtx_metrics = hmtx.metrics
    glyph_order = font.getGlyphOrder()
    special_name_set = set(special_names)
    has_special_quote_translation = any(
        glyph_name in glyf
        and (m := hmtx_metrics.get(glyph_name)) is not None
        and m[0] == match_width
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
    shifted_glyphs = {
        name
        for name in glyph_order
        if name not in special_name_set
        and name in glyf
        and (m := hmtx_metrics.get(name)) is not None
        and m[0] == match_width
    }
    cjk_count = 0
    punctuation_count = 0
    for glyph_name in glyph_order:
        active_target_width = (
            glyph_target_widths.get(glyph_name, target_width)
            if glyph_target_widths
            else target_width
        )
        width, lsb = hmtx_metrics[glyph_name]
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
            apply_thicken=False,
        ),
        recalc_composite_bounds=False,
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
        recalc_composite_bounds=False,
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
        clear_glyph_program(glyph)
        hmtx[glyph_name] = (target_width, lsb)
        return True
    glyph.coordinates.scale((scale_w, scale_h))
    glyph.coordinates.translate((delta, 0))
    glyph.coordinates.toInt()
    glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax = glyph.coordinates.calcIntBounds()
    clear_glyph_program(glyph)
    hmtx[glyph_name] = (target_width, glyph.xMin)
    return True
