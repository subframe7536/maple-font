from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.pointPen import (
    AbstractPointPen,
    DecomposingPointPen,
    PointToSegmentPen,
)
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import newTable

from scripts.feature.apply.source import (
    FeatureSubstitution,
    PreparedFeatureSource,
    prepare_feature_source,
)
from scripts.font_ops.fonttools import TTFont

if TYPE_CHECKING:
    from collections.abc import Mapping

    from fontTools.designspaceLib import DesignSpaceDocument
    from ufoLib2.objects.glyph import Glyph

    from scripts.config.base import ResolvedConfig

_IDENTITY_TRANSFORM = (1, 0, 0, 1, 0, 0)
_COMPILED_OT_TAGS = ("GDEF", "GSUB", "GPOS")
_COMPILED_FEATURE_CACHE_MAX = 8
_CompiledNameRecord = tuple[int, int, int, int, str]
_CompiledFeatureEntry = tuple[
    tuple[FeatureSubstitution, ...],
    dict[str, bytes],
    tuple[_CompiledNameRecord, ...],
]
_COMPILED_FEATURE_CACHE: dict[tuple[Any, ...], _CompiledFeatureEntry] = {}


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


class _DecomposeSourcesPointPen(DecomposingPointPen):
    """Draw a glyph, inlining only the components that reference ``sources``."""

    def __init__(
        self,
        glyph_set: Any,
        output_pen: AbstractPointPen,
        sources: frozenset[str],
    ) -> None:
        super().__init__(glyph_set)
        self._output_pen = output_pen
        self._sources = sources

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
        if baseGlyphName in self._sources:
            super().addComponent(baseGlyphName, transformation, identifier, **kwargs)
        else:
            self._output_pen.addComponent(
                baseGlyphName, transformation, identifier, **kwargs
            )


def _decompose_ligature_components(font: Any, sources: frozenset[str]) -> None:
    """Keep unencoded ligature glyphs from following baked outlines.

    Ligature glyphs such as ``asciitilde_equal.liga.ss09`` can be composites of
    a baked source like ``equal_equal.liga``. At runtime only the substituted
    glyph changes, so the components are decomposed before the outline is baked.
    Encoded glyphs (accented letters) keep following their base on purpose.
    """
    for glyph in font:
        if (
            glyph.unicodes
            or ".liga" not in str(glyph.name)
            or not any(c.baseGlyph in sources for c in glyph.components)
        ):
            continue
        snapshot = deepcopy(glyph)
        glyph.clearContours()
        glyph.clearComponents()
        snapshot.drawPoints(
            _DecomposeSourcesPointPen(font, glyph.getPointPen(), sources)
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
        # A target may itself be a baked source. Copy the unbaked outline so
        # the result does not depend on the substitution order.
        sources = {substitution.source for substitution in substitutions}
        _decompose_ligature_components(font, frozenset(sources))
        snapshots = {
            substitution.target: deepcopy(font[substitution.target])
            for substitution in substitutions
            if substitution.target in sources and substitution.target in font
        }
        for substitution in substitutions:
            if substitution.source not in font or substitution.target not in font:
                continue
            _copy_ufo_outline(
                font[substitution.source],
                snapshots.get(substitution.target, font[substitution.target]),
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
    # A target may itself be a baked source. Copy the unbaked data so the
    # result does not depend on the substitution order.
    original_glyphs = dict(glyphs)
    original_metrics = dict(metrics)
    original_variations = dict(variations) if variations is not None else None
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
        glyphs[substitution.source] = deepcopy(original_glyphs[substitution.target])
        metrics[substitution.source] = original_metrics[substitution.target]
        if variations is not None and original_variations is not None:
            variations[substitution.source] = deepcopy(
                original_variations.get(substitution.target, [])
            )


def _name_record_key(record: Any) -> _CompiledNameRecord:
    return (
        int(record.nameID),
        int(record.platformID),
        int(record.platEncID),
        int(record.langID),
        record.toUnicode(),
    )


def _apply_compiled_entry(font: TTFont, entry: _CompiledFeatureEntry) -> None:
    _, table_bytes, extra_names = entry
    for tag, data in table_bytes.items():
        table = newTable(tag)
        table.decompile(data, font)
        font[tag] = table
    if extra_names:
        if "name" not in font:
            font["name"] = newTable("name")
        name_table = font["name"]
        existing = {_name_record_key(record) for record in name_table.names}
        for name_id, platform_id, plat_enc_id, lang_id, text in extra_names:
            key = (name_id, platform_id, plat_enc_id, lang_id, text)
            if key not in existing:
                name_table.setName(text, name_id, platform_id, plat_enc_id, lang_id)
                existing.add(key)


def _get_or_compile_feature_entry(
    config: ResolvedConfig,
    glyph_names: tuple[str, ...],
    issue_fea_dir: str | Path,
    *,
    is_italic: bool,
    is_cn: bool,
    fea_path: str,
    glyph_aliases: Mapping[str, str] | None,
    base_name_table: Any | None,
) -> _CompiledFeatureEntry:
    fea_file = Path(fea_path)
    fea_mtime_ns = fea_file.stat().st_mtime_ns if fea_file.is_file() else 0
    max_name_id = (
        max((int(r.nameID) for r in base_name_table.names), default=255)
        if base_name_table is not None
        else 255
    )
    high_names = (
        tuple(
            sorted(
                _name_record_key(r)
                for r in base_name_table.names
                if int(r.nameID) >= 256
            )
        )
        if base_name_table is not None
        else ()
    )
    freeze_key = tuple(sorted(config.feature_freeze.items()))
    alias_key = tuple(sorted(glyph_aliases.items())) if glyph_aliases else ()
    cache_key = (
        glyph_names,
        is_italic,
        is_cn,
        config.apply_fea_file,
        fea_path,
        fea_mtime_ns,
        config.feature.normal,
        config.infinite_arrow,
        config.remove_tag_liga,
        tuple((entry.source, entry.target) for entry in config.custom_tag),
        config.enable_ligature,
        freeze_key,
        tuple(sorted(config.feature.normal_implied)),
        alias_key,
        max_name_id,
        high_names,
    )
    cached = _COMPILED_FEATURE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    prepared = prepare_feature_source(
        config,
        glyph_names=glyph_names,
        issue_fea_dir=issue_fea_dir,
        is_italic=is_italic,
        is_cn=is_cn,
        fea_path=fea_path,
        glyph_aliases=glyph_aliases,
    )
    table_bytes: dict[str, bytes] = {}
    extra_names: tuple[_CompiledNameRecord, ...] = ()
    if prepared.source:
        scratch = TTFont(recalcTimestamp=False)
        try:
            scratch.setGlyphOrder(list(glyph_names))
            before_names: set[_CompiledNameRecord] = set()
            if base_name_table is not None:
                scratch["name"] = deepcopy(base_name_table)
                before_names = {_name_record_key(r) for r in scratch["name"].names}
            addOpenTypeFeaturesFromString(scratch, prepared.source)
            for tag in _COMPILED_OT_TAGS:
                if tag in scratch:
                    table_bytes[tag] = scratch[tag].compile(scratch)
            if "name" in scratch:
                extra_names = tuple(
                    _name_record_key(r)
                    for r in scratch["name"].names
                    if _name_record_key(r) not in before_names
                )
        finally:
            scratch.close()

    entry: _CompiledFeatureEntry = (prepared.substitutions, table_bytes, extra_names)
    if len(_COMPILED_FEATURE_CACHE) >= _COMPILED_FEATURE_CACHE_MAX:
        _COMPILED_FEATURE_CACHE.pop(next(iter(_COMPILED_FEATURE_CACHE)))
    _COMPILED_FEATURE_CACHE[cache_key] = entry
    return entry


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
    entry = _get_or_compile_feature_entry(
        config,
        tuple(font.getGlyphOrder()),
        issue_fea_dir,
        is_italic=is_italic,
        is_cn=is_cn,
        fea_path=fea_path,
        glyph_aliases=glyph_aliases,
        base_name_table=font.get("name", None),
    )
    _apply_compiled_entry(font, entry)
    apply_ttfont_substitutions(font, entry[0], outline_tags)
    return entry[0]
