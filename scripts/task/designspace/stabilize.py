from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, cast

from fontmake.compatibility import CompatibilityChecker

if TYPE_CHECKING:
    from fontTools.designspaceLib import DesignSpaceDocument, SourceDescriptor
    from ufoLib2 import Font as UFOFont

TAG_GLYPH_PREFIX = "tag_"
BACKGROUND_GLYPH_MARKER = ".bg"
INTEGER_GRID = Decimal(1)


class IssueCollectingCompatibilityChecker(CompatibilityChecker):
    """Run fontmake's compatibility checks without logging every glyph."""

    def __init__(self, fonts: list[Any], default_source_idx: int):
        super().__init__(fonts, default_source_idx)
        self.glyph_issues: dict[str, set[str]] = {}

    def ensure_all_same(self, func: Any, objs: list[Any], what: str) -> bool:
        values = {func(value) for value in objs}
        if len(values) < 2:
            return True

        glyph_context = self.context[0]
        glyph_name = glyph_context.removeprefix("glyph ")
        detail = " ".join((*self.context[1:], what))
        if what == "base glyph":
            master_values = ", ".join(
                f"{font.info.styleName or 'Unknown'}={func(value)}"
                for font, value in zip(self.current_fonts, objs, strict=False)
            )
            detail = f"{detail}: {master_values}"
        self.glyph_issues.setdefault(glyph_name, set()).add(detail)
        self.okay = False
        return False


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
    source_fonts = [source.font for source in sources]
    checker = IssueCollectingCompatibilityChecker(
        source_fonts,
        sources.index(default_source),
    )
    checker.check()
    return [
        {
            "glyph": glyph_name,
            "kind": "incompatible_masters",
            "details": sorted(details),
        }
        for glyph_name, details in sorted(checker.glyph_issues.items())
    ]
