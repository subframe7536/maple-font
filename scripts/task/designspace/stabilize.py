from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from fontTools.designspaceLib import DesignSpaceDocument, SourceDescriptor
    from ufoLib2 import Font as UFOFont
    from ufoLib2.objects.glyph import Glyph

TAG_GLYPH_PREFIX = "tag_"
BACKGROUND_GLYPH_MARKER = ".bg"
INTEGER_GRID = Decimal(1)


def _is_empty(glyph: Glyph) -> bool:
    return not (glyph.contours or glyph.components or glyph.anchors)


def _glyph_compatibility_issues(masters: list[tuple[UFOFont, Glyph]]) -> list[str]:
    glyphs = [glyph for _, glyph in masters]
    issues: set[str] = set()
    if len({len(glyph.contours) for glyph in glyphs}) > 1:
        issues.add("number of contours")
    else:
        for index, contours in enumerate(
            zip(*(glyph.contours for glyph in glyphs), strict=True)
        ):
            if len({len(contour) for contour in contours}) > 1:
                issues.add(f"contour {index} number of points")
                continue
            for point_index, points in enumerate(zip(*contours, strict=True)):
                if len({point.type for point in points}) > 1:
                    issues.add(f"contour {index} point {point_index} point type")

    anchors = [glyph.anchors for glyph in glyphs]
    if (
        len({tuple(sorted(anchor.name or "" for anchor in group)) for group in anchors})
        > 1
    ):
        issues.add("anchors")
    for group in zip(*anchors, strict=False):
        name = group[0].name
        if name and name.startswith("*"):
            contexts = {
                glyph.lib.get("public.objectLibs", {})
                .get(anchor.identifier, {})
                .get("GPOS_Context", "None")
                .strip()
                for glyph, anchor in zip(glyphs, group, strict=True)
            }
            if len(contexts) > 1:
                issues.add(f"anchor {name} GPOS context")

    if len({len(glyph.components) for glyph in glyphs}) > 1:
        issues.add("number of components")
    else:
        for index, components in enumerate(
            zip(*(glyph.components for glyph in glyphs), strict=True)
        ):
            if len({component.baseGlyph for component in components}) > 1:
                values = ", ".join(
                    f"{font.info.styleName or 'Unknown'}={component.baseGlyph}"
                    for (font, _), component in zip(masters, components, strict=True)
                )
                issues.add(f"component {index} base glyph: {values}")
    return sorted(issues)


def _as_decimal(value: float | int) -> Decimal:
    return Decimal(str(value))


def _quantize_stabilized_value(value: Decimal) -> int:
    """Round platform-sensitive geometry onto the committed integer grid."""
    return int(value.quantize(INTEGER_GRID, rounding=ROUND_HALF_UP))


def _is_stabilized_glyph(glyph_name: str) -> bool:
    return (
        glyph_name.startswith(TAG_GLYPH_PREFIX) or BACKGROUND_GLYPH_MARKER in glyph_name
    )


def _stabilized_glyph_has_matching_topology(*glyphs: Any) -> bool:
    contour_counts = {len(glyph.contours) for glyph in glyphs}
    if len(contour_counts) != 1:
        return False
    return all(
        len({len(contour) for contour in contours}) == 1
        for contours in zip(*(glyph.contours for glyph in glyphs), strict=True)
    )


def _interpolate_stabilized_glyph(
    target: Any,
    low: Any,
    high: Any,
    factor: Decimal,
) -> None:
    for target_contour, low_contour, high_contour in zip(
        target.contours,
        low.contours,
        high.contours,
        strict=True,
    ):
        for target_point, low_point, high_point in zip(
            target_contour,
            low_contour,
            high_contour,
            strict=True,
        ):
            low_x = _as_decimal(low_point.x)
            low_y = _as_decimal(low_point.y)
            target_point.x = float(low_x + (_as_decimal(high_point.x) - low_x) * factor)
            target_point.y = float(low_y + (_as_decimal(high_point.y) - low_y) * factor)

    low_width = _as_decimal(low.width)
    target.width = float(low_width + (_as_decimal(high.width) - low_width) * factor)


def _quantize_stabilized_glyph(glyph: Any) -> None:
    glyph.width = _quantize_stabilized_value(_as_decimal(glyph.width))
    for contour in glyph.contours:
        for point in contour:
            point.x = _quantize_stabilized_value(_as_decimal(point.x))
            point.y = _quantize_stabilized_value(_as_decimal(point.y))


def _canonicalize_platform_sensitive_glyphs(
    sources: list[SourceDescriptor],
    default_source: SourceDescriptor,
    axis_name: str,
) -> None:
    """Derive platform-sensitive default geometry from endpoints and quantize it."""
    font_sources: list[tuple[SourceDescriptor, UFOFont]] = [
        (source, cast("UFOFont", source.font))
        for source in sources
        if source.font is not None
    ]
    if not font_sources:
        return

    glyph_names = sorted(set().union(*(set(font.keys()) for _, font in font_sources)))
    glyph_names = [name for name in glyph_names if _is_stabilized_glyph(name)]
    if not glyph_names:
        return

    ordered_sources = sorted(
        font_sources,
        key=lambda item: _as_decimal(item[0].location[axis_name]),
    )
    low_source, low_font = ordered_sources[0]
    high_source, high_font = ordered_sources[-1]
    default_font = next(
        (font for source, font in font_sources if source is default_source), None
    )
    if default_font is None:
        return
    default_location = _as_decimal(default_source.location[axis_name])
    low_location = _as_decimal(low_source.location[axis_name])
    high_location = _as_decimal(high_source.location[axis_name])

    if (
        low_source is not default_source
        and high_source is not default_source
        and low_location < default_location < high_location
    ):
        factor = (default_location - low_location) / (high_location - low_location)
        for glyph_name in glyph_names:
            if not all(
                glyph_name in font for font in (low_font, default_font, high_font)
            ):
                continue
            low_glyph = low_font[glyph_name]
            default_glyph = default_font[glyph_name]
            high_glyph = high_font[glyph_name]
            if _stabilized_glyph_has_matching_topology(
                low_glyph, default_glyph, high_glyph
            ):
                _interpolate_stabilized_glyph(
                    default_glyph, low_glyph, high_glyph, factor
                )

    for _, font in font_sources:
        for glyph_name in glyph_names:
            if glyph_name in font:
                _quantize_stabilized_glyph(font[glyph_name])


def _strip_ligature_unicodes(sources: list[SourceDescriptor]) -> None:
    """Keep .liga glyphs out of cmap even if Glyphs auto-assigns unicodes."""
    for source in sources:
        if source.font is None:
            continue
        for glyph in source.font:
            if (glyph.name or "").endswith(".liga") and glyph.unicodes:
                glyph.unicodes = []


def _backfill_missing_glyphs_from_default(
    sources: list[SourceDescriptor],
    default_source: SourceDescriptor,
    designspace: DesignSpaceDocument,
) -> list[dict[str, Any]]:
    skip_export = set(designspace.lib.get("public.skipExportGlyphs", ()))
    glyph_names = sorted(
        set().union(
            *(set(source.font.keys()) for source in sources if source.font is not None)
        )
        - skip_export
    )
    errors: list[dict[str, Any]] = []
    default_font = default_source.font
    assert default_font is not None

    for glyph_name in glyph_names:
        available_sources = [
            source
            for source in sources
            if source.font is not None and glyph_name in source.font
        ]
        missing_sources = [
            source
            for source in sources
            if source.font is not None and glyph_name not in source.font
        ]
        if not missing_sources:
            continue
        if glyph_name not in default_font:
            errors.append(
                {
                    "glyph": glyph_name,
                    "kind": "missing_regular_master_layer",
                    "available_masters": [
                        source.styleName or source.name or "Unknown"
                        for source in available_sources
                    ],
                    "missing_masters": [
                        source.styleName or source.name or "Unknown"
                        for source in missing_sources
                    ],
                }
            )
            continue
        default_glyph = default_font[glyph_name]
        for source in missing_sources:
            assert source.font is not None
            source.font.addGlyph(default_glyph.copy())

    return errors


def _collect_master_compatibility_errors(
    sources: list[SourceDescriptor], default_source: SourceDescriptor
) -> list[dict[str, Any]]:
    default_font = default_source.font
    assert default_font is not None
    fonts = [source.font for source in sources if source.font is not None]
    skip_export = set(default_font.lib.get("public.skipExportGlyphs", ()))
    errors: list[dict[str, Any]] = []
    for name in sorted(set(default_font.keys()) - skip_export):
        default_is_empty = _is_empty(default_font[name])
        masters = [(font, font[name]) for font in fonts if name in font]
        if not default_is_empty:
            masters = [(font, glyph) for font, glyph in masters if not _is_empty(glyph)]
        if len(masters) < 2:
            continue
        if details := _glyph_compatibility_issues(masters):
            errors.append(
                {"glyph": name, "kind": "incompatible_masters", "details": details}
            )
    return errors
