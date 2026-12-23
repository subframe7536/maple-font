from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    SourceDescriptor,
)
from fontTools.misc.roundTools import otRound
from fontTools.pens.qu2cuPen import Qu2CuPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.statisticsPen import StatisticsPen
from glyphsLib import load, to_designspace
from ufo2ft.constants import FEATURE_WRITERS_KEY, FILTERS_KEY

from scripts.font_ops.names import parse_style_name
from scripts.task.designspace.stabilize import (
    _backfill_missing_glyphs_from_default,
    _canonicalize_platform_sensitive_glyphs,
    _collect_master_compatibility_errors,
    _strip_ligature_unicodes,
)
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from ufoLib2 import Font as UFOFont

SourceStyle = Literal["regular", "italic"]

_QUADRATIC_MAX_ERR = 0.5


def _convert_quadratic_glyphs(font: UFOFont) -> list[str]:
    """Upgrade TrueType curve segments to cubic; overlap removal rejects qcurve."""
    converted: list[str] = []
    for glyph in font:
        original = RecordingPen()
        glyph.draw(original)
        if not any(op == "qCurveTo" for op, _ in original.value):
            continue
        result = RecordingPen()
        original.replay(Qu2CuPen(result, max_err=_QUADRATIC_MAX_ERR, all_cubic=True))
        glyph.clearContours()
        glyph.clearComponents()
        result.replay(glyph.getPen())
        converted.append(glyph.name or "<unnamed>")
    return converted


_ALLOWED_MASTERS: dict[SourceStyle, frozenset[str]] = {
    "regular": frozenset({"Thin", "Regular", "ExtraBold"}),
    "italic": frozenset({"ThinItalic", "Italic", "ExtraBoldItalic"}),
}


def _collect_unmatched_master_layer_errors(
    glyphs_font: Any,
) -> tuple[dict[str, Any], ...]:
    master_ids = {master.id for master in glyphs_font.masters}
    errors: list[dict[str, Any]] = []
    for glyph in glyphs_font.glyphs:
        if not glyph.export:
            continue
        if any(layer.layerId in master_ids for layer in glyph.layers):
            continue
        errors.append(
            {
                "glyph": glyph.name,
                "kind": "no_matching_master_layer",
                "layer_ids": [layer.layerId for layer in glyph.layers],
                "layer_names": [layer.name for layer in glyph.layers],
            }
        )
    return tuple(errors)


def _validate_master_names(
    designspace: DesignSpaceDocument,
    style: SourceStyle,
    path: Path,
) -> None:
    allowed = _ALLOWED_MASTERS[style]
    default_master = "Italic" if style == "italic" else "Regular"
    actual = [
        source.styleName or (source.font.info.styleName if source.font else "") or ""
        for source in designspace.sources
    ]
    if len(actual) == 1 and actual[0] == default_master:
        return
    unexpected = sorted(set(actual) - allowed)
    missing = sorted(allowed - set(actual))
    if unexpected or missing:
        parts = []
        if unexpected:
            parts.append(f"unexpected={unexpected}")
        if missing:
            parts.append(f"missing={missing}")
        raise ValueError(
            f"Invalid masters in {path} (allowed={sorted(allowed)}): {', '.join(parts)}"
        )


@dataclass(frozen=True, slots=True)
class ConvertedGlyphsSource:
    source_path: Path
    style: SourceStyle
    designspace: DesignSpaceDocument
    errors: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True, slots=True)
class PreparedGlyphsSource:
    source_path: Path
    style: SourceStyle
    designspace: DesignSpaceDocument
    errors: tuple[dict[str, Any], ...]


def infer_source_style(source_path: str | Path) -> SourceStyle:
    """Infer the source style from the exported Glyphs filename."""
    return "italic" if "-italic" in Path(source_path).stem.lower() else "regular"


def convert_glyphs_source(
    source_path: str | Path,
    style: SourceStyle | None = None,
    *,
    feature_source: str = "",
) -> ConvertedGlyphsSource:
    """Convert one Glyphs export and attach the provided OpenType feature source."""
    path = Path(source_path)
    resolved_style = style or infer_source_style(path)
    with path.open(encoding="utf-8") as source_file:
        glyphs_font = load(source_file)
    # Project-generated features are authoritative and also avoid GlyphsLib
    # interpreting FontLab-specific tokens embedded in exported feature names.
    glyphs_font.classes = []
    glyphs_font.featurePrefixes = []
    glyphs_font.features = []
    source_errors = _collect_unmatched_master_layer_errors(glyphs_font)
    designspace = to_designspace(
        glyphs_font,
        generate_GDEF=False,
        minimal=True,
        store_editor_state=False,
        write_skipexportglyphs=True,
    )
    for source in designspace.sources:
        if source.font is None:
            raise ValueError(f"Glyphs source master has no UFO font: {path}")
        source.font.features.text = feature_source
        converted = _convert_quadratic_glyphs(source.font)
        if converted:
            logger.info(
                "Upgrade quadratic segments to cubic: path=%s, master=%s, glyphs=%s",
                path.name,
                source.styleName or source.name or "Unknown",
                ", ".join(converted),
            )

    weight_axis = next((axis for axis in designspace.axes if axis.tag == "wght"), None)
    if weight_axis is None:
        raise ValueError(f"Glyphs source is missing a wght axis: {path}")
    weight_axis.default = 400

    if resolved_style == "italic":
        _rename_italic_masters(designspace)

    _validate_master_names(designspace, resolved_style, path)

    return ConvertedGlyphsSource(
        path, resolved_style, designspace, errors=source_errors
    )


def _rename_italic_masters(designspace: DesignSpaceDocument) -> None:
    """Give italic UFO masters unique names without changing instance names."""
    for source in designspace.sources:
        if source.font is None:
            raise ValueError(f"Glyphs source master has no UFO font: {source.name}")
        current_style = source.styleName or source.font.info.styleName or ""
        if current_style == "Regular":
            italic_style = "Italic"
        elif current_style.endswith("Italic"):
            italic_style = current_style
        else:
            italic_style = f"{current_style}Italic"

        family_name = source.font.info.familyName or "Untitled"
        family_compact = family_name.replace(" ", "")
        source.name = f"{family_name} {italic_style}"
        source.styleName = italic_style
        source.filename = f"{family_compact}-{italic_style}.ufo"
        source.font.info.styleName = italic_style


def _configure_weight_axis_and_defaults(
    designspace: DesignSpaceDocument, path: Path
) -> tuple[str, SourceDescriptor]:
    weight_axis = next((axis for axis in designspace.axes if axis.tag == "wght"), None)
    if not isinstance(weight_axis, AxisDescriptor) or weight_axis.name is None:
        raise ValueError(f"Glyphs source requires a continuous named wght axis: {path}")
    weight_axis.default = 400
    axis_name = weight_axis.name

    sources = list(designspace.sources)
    default_source = next(
        (source for source in sources if source.location.get(axis_name) == 400),
        None,
    )
    if default_source is None or default_source.font is None:
        raise ValueError(f"Glyphs source is missing a wght 400 master: {path}")
    return axis_name, default_source


def _fix_italic_metadata(font: UFOFont) -> None:
    """Measure the master once, before TTF and CFF round outlines differently."""
    glyph_name = next((name for name in ("H", "uni0048") if name in font), None)
    if glyph_name is None:
        raise ValueError("The master does not contain the glyph 'H' or 'uni0048'.")
    pen = StatisticsPen(font)
    font[glyph_name].draw(pen)
    angle = -math.degrees(math.atan(pen.slant))
    info = font.info
    if not info.unitsPerEm:
        raise ValueError("The master needs unitsPerEm to calculate the caret slope.")
    # Ignore tiny deviations from the design angle in exported coordinates.
    info.italicAngle = round(angle, 3) if abs(angle) >= 2 else 0
    info.openTypeHheaCaretSlopeRise = (
        otRound(info.unitsPerEm) if info.italicAngle else 1
    )
    info.openTypeHheaCaretSlopeRun = otRound(
        math.tan(math.radians(-info.italicAngle)) * info.openTypeHheaCaretSlopeRise
    )


def _set_instance_style_maps(designspace: DesignSpaceDocument) -> None:
    # Fontmake uses instance style maps for OS/2.fsSelection and head.macStyle.
    # Only Regular, Italic, Bold and Bold Italic share the base RIBBI family.
    for instance in designspace.instances:
        if not instance.familyName or not instance.styleName:
            raise ValueError(f"Missing family or style on instance {instance.name}")
        suffix, subfamily, preferred, _, _ = parse_style_name(
            instance.styleName.replace(" ", "")
        )
        # Keep spaced instance names (e.g. Bold Italic) in sync with fvar.
        instance.styleName = preferred
        instance.name = f"{instance.familyName} {preferred}"
        instance.styleMapFamilyName = instance.familyName + suffix
        instance.styleMapStyleName = subfamily.lower()


def _normalize_source_master_infos(
    sources: list[SourceDescriptor], default_source: SourceDescriptor, path: Path
) -> None:
    for source in sources:
        is_default = source is default_source
        source.copyLib = is_default
        source.copyGroups = is_default
        source.copyFeatures = is_default
        source.copyInfo = is_default
        if source.font is None:
            raise ValueError(f"Glyphs source master has no UFO font: {path}")
        _fix_italic_metadata(source.font)
        info = source.font.info
        info.postscriptIsFixedPitch = True
        info.openTypeOS2Type = []
        if not (info.openTypeOS2VendorID or "").strip():
            info.openTypeOS2VendorID = "SUBF"
        panose: list[int] = list(info.openTypeOS2Panose or (0,) * 10)
        panose[0] = 2
        panose[3] = 9
        info.openTypeOS2Panose = panose
        info.openTypeGaspRangeRecords = [
            {
                "rangeMaxPPEM": 65535,
                "rangeGaspBehavior": [0, 1, 2, 3],
            }
        ]
        # GlyphsLib adds this pre-filter by default. Maple keeps the exported
        # contours, including their open corners, across local and GF builds.
        filters = [
            item
            for item in source.font.lib.get(FILTERS_KEY, [])
            if not (
                item.get("namespace") == "glyphsLib.filters"
                and item.get("name") == "eraseOpenCorners"
            )
        ]
        if filters:
            source.font.lib[FILTERS_KEY] = filters
        else:
            source.font.lib.pop(FILTERS_KEY, None)
        source.font.lib[FEATURE_WRITERS_KEY] = [
            writer
            for writer in source.font.lib.get(FEATURE_WRITERS_KEY, [])
            if writer.get("class") == "GdefFeatureWriter"
        ]


def prepare_static_source(converted: ConvertedGlyphsSource) -> PreparedGlyphsSource:
    """Apply configuration-independent normalization before committing UFOs."""
    path = converted.source_path
    designspace = converted.designspace
    axis_name, default_source = _configure_weight_axis_and_defaults(designspace, path)
    sources = list(designspace.sources)

    _canonicalize_platform_sensitive_glyphs(sources, default_source, axis_name)
    _strip_ligature_unicodes(sources)
    _normalize_source_master_infos(sources, default_source, path)
    _set_instance_style_maps(designspace)

    errors = list(converted.errors)
    errors.extend(
        _backfill_missing_glyphs_from_default(sources, default_source, designspace)
    )
    errors.extend(_collect_master_compatibility_errors(sources, default_source))
    errors.sort(key=lambda item: (item["glyph"], item["kind"]))

    return PreparedGlyphsSource(
        source_path=path,
        style=converted.style,
        designspace=designspace,
        errors=tuple(errors),
    )
