from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.pointPen import AbstractPointPen, PointToSegmentPen
from fontTools.pens.transformPen import TransformPen

from scripts.feature.apply.source import (
    FeatureSubstitution,
    PreparedFeatureSource,
    prepare_feature_source,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from fontTools.designspaceLib import DesignSpaceDocument
    from ufoLib2.objects.glyph import Glyph

    from scripts.config.base import ResolvedConfig
    from scripts.font_ops.fonttools import TTFont

_IDENTITY_TRANSFORM = (1, 0, 0, 1, 0, 0)


class _InlineSelfRefPointPen(AbstractPointPen):
    """A PointPen wrapper that replaces self-referential component calls with the
    snapshot glyph's own outline, preserving the drawing order of the target."""

    def __init__(
        self, output_pen: AbstractPointPen, source_name: str, snapshot: Glyph
    ) -> None:
        self._output_pen = output_pen
        self._source_name = source_name
        self._snapshot = snapshot

    def beginPath(self, identifier: str | None = None, **kwargs: Any) -> None:
        self._output_pen.beginPath(identifier, **kwargs)

    def endPath(self) -> None:
        self._output_pen.endPath()

    def addPoint(
        self,
        pt: tuple[float, float],
        segmentType: str | None = None,
        smooth: bool = False,
        name: str | None = None,
        identifier: str | None = None,
        **kwargs: Any,
    ) -> None:
        self._output_pen.addPoint(pt, segmentType, smooth, name, identifier, **kwargs)

    def addComponent(
        self,
        baseGlyphName: str,
        transformation: Any,
        identifier: Any = None,
        **kwargs: Any,
    ) -> None:
        if baseGlyphName == self._source_name:
            # Replace the self-referential component with the snapshot's actual
            # outline so that no glyph ends up referencing itself.
            if transformation == _IDENTITY_TRANSFORM:
                self._snapshot.drawPoints(self._output_pen)
            else:
                self._snapshot.draw(
                    TransformPen(PointToSegmentPen(self._output_pen), transformation)
                )
        else:
            self._output_pen.addComponent(
                baseGlyphName, transformation, identifier, **kwargs
            )


def _copy_ufo_outline(source: Glyph, target: Glyph) -> None:
    source_name = source.name

    # If target contains a component that directly references source, copying it
    # verbatim would create a self-referential cycle (e.g. z.cv10 -> z => z).
    # Snapshot source first so the self-referential component can be inlined.
    has_self_ref = source_name is not None and any(
        c.baseGlyph == source_name for c in target.components
    )
    snapshot = deepcopy(source) if has_self_ref else None

    source.clearContours()
    source.clearComponents()

    if snapshot is not None:
        assert source_name is not None
        point_pen = source.getPointPen()
        target.drawPoints(_InlineSelfRefPointPen(point_pen, source_name, snapshot))
    else:
        target.drawPoints(source.getPointPen())

    source.width = target.width
    source.height = target.height


def apply_standard_zero(designspace: DesignSpaceDocument) -> None:
    """Swap zero glyph roles so the registered `zero` feature selects slashes."""
    for descriptor in designspace.sources:
        font = descriptor.font
        if font is None:
            raise ValueError(f"Designspace source master has no UFO font: {descriptor}")
        if "zero" not in font or "zero.zero" not in font:
            continue

        zero = font["zero"]
        slashed_zero = font["zero.zero"]
        zero_snapshot = deepcopy(zero)
        slashed_zero_snapshot = deepcopy(slashed_zero)
        _copy_ufo_outline(zero, slashed_zero_snapshot)
        _copy_ufo_outline(slashed_zero, zero_snapshot)


def apply_ufo_substitutions(
    designspace: DesignSpaceDocument,
    substitutions: tuple[FeatureSubstitution, ...],
) -> None:
    """Bake single substitutions into every master without replacing metadata."""
    for descriptor in designspace.sources:
        font = descriptor.font
        if font is None:
            raise ValueError(f"Designspace source master has no UFO font: {descriptor}")
        for substitution in substitutions:
            if substitution.source not in font or substitution.target not in font:
                continue
            _copy_ufo_outline(
                font[substitution.source],
                font[substitution.target],
            )


def prepare_designspace_features(
    config: ResolvedConfig,
    designspace: DesignSpaceDocument,
    *,
    issue_fea_dir: str | Path,
    is_italic: bool,
    fea_path: str,
) -> PreparedFeatureSource:
    """Freeze master outlines and attach final feature source before Fontmake."""
    default_source = designspace.findDefault()
    if default_source is None or default_source.font is None:
        raise ValueError("Designspace source is missing a default UFO font")
    glyph_names = tuple(default_source.font.keys())
    prepared = prepare_feature_source(
        config,
        glyph_names=glyph_names,
        issue_fea_dir=issue_fea_dir,
        is_italic=is_italic,
        is_cn=False,
        fea_path=fea_path,
    )
    if config.feature.standard_zero:
        apply_standard_zero(designspace)
    apply_ufo_substitutions(designspace, prepared.substitutions)
    for descriptor in designspace.sources:
        if descriptor.font is None:
            raise ValueError(f"Designspace source master has no UFO font: {descriptor}")
        descriptor.font.features.text = prepared.source
    return prepared


def apply_ttfont_substitutions(
    font: TTFont,
    substitutions: tuple[FeatureSubstitution, ...],
    outline_tags: frozenset[str],
) -> None:
    """Bake selected glyph substitutions, including variable outline deltas."""
    if not substitutions or "glyf" not in font or "hmtx" not in font:
        return
    glyphs = font.table("glyf").glyphs
    metrics = font.table("hmtx").metrics
    variations = font["gvar"].variations if "gvar" in font else None
    for substitution in substitutions:
        if substitution.tag not in outline_tags:
            continue
        if (
            substitution.source not in glyphs
            or substitution.source not in metrics
            or substitution.target not in glyphs
            or substitution.target not in metrics
        ):
            continue
        glyphs[substitution.source] = deepcopy(glyphs[substitution.target])
        metrics[substitution.source] = metrics[substitution.target]
        if variations is not None:
            variations[substitution.source] = deepcopy(
                variations.get(substitution.target, [])
            )


def apply_binary_features(
    config: ResolvedConfig,
    font: TTFont,
    issue_fea_dir: str | Path,
    *,
    is_italic: bool,
    is_cn: bool,
    fea_path: str,
    outline_tags: frozenset[str] = frozenset(),
    glyph_aliases: Mapping[str, str] | None = None,
) -> tuple[FeatureSubstitution, ...]:
    """Apply prepared tables and optionally freeze late-available binary glyphs."""
    prepared = prepare_feature_source(
        config,
        glyph_names=tuple(font.getGlyphOrder()),
        issue_fea_dir=issue_fea_dir,
        is_italic=is_italic,
        is_cn=is_cn,
        fea_path=fea_path,
        glyph_aliases=glyph_aliases,
    )
    if prepared.source:
        addOpenTypeFeaturesFromString(font, prepared.source)
    apply_ttfont_substitutions(font, prepared.substitutions, outline_tags)
    return prepared.substitutions
