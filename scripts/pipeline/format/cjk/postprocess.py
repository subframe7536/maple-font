from __future__ import annotations

from collections import deque
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.cjk.config.parser import validate_narrowed_glyph_width_rules
from scripts.feature.apply.fonts import (
    apply_binary_features,
    apply_ttfont_substitutions,
)
from scripts.feature.catalog import CJK_FEATURES
from scripts.font_ops.metadata import set_meta_table, sync_ribbi_style_metadata
from scripts.font_ops.metrics import adjust_line_height, verify_glyph_width
from scripts.font_ops.names import (
    is_ribbi_bold,
    parse_style_name,
    update_font_names,
)
from scripts.font_ops.opentype import remove_target_glyph
from scripts.font_ops.transform.cjk import (
    build_cjk_transform_config,
    change_glyph_width_or_scale,
)
from scripts.font_ops.transform.glyph import (
    smart_change_width,
    update_advance_width_max,
)
from scripts.pipeline.paths import (
    OUT,
    feature_path,
    read_glyph_aliases,
    read_vertical_metric,
)
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import Any

    from scripts.cjk.config.models import CJKNarrowedGlyphWidthRule
    from scripts.config.base import (
        CJKCommonBuildOptions,
        ResolvedCJKBuildEntry,
        ResolvedConfig,
    )
    from scripts.feature.apply.source import FeatureSubstitution
    from scripts.font_ops.fonttools import TTFont


def build_cjk_family_name(font_config: ResolvedConfig, locale_suffix: str) -> str:
    return f"{font_config.family_name} {_cjk_locale_name(font_config, locale_suffix)}"


def build_cjk_postscript_prefix(font_config: ResolvedConfig, locale_suffix: str) -> str:
    return f"{font_config.family_name_compact}-{_cjk_locale_name(font_config, locale_suffix)}"


def _cjk_locale_name(font_config: ResolvedConfig, locale_suffix: str) -> str:
    """Avoid repeating the NF profile marker in generated CJK names."""
    nf_prefix = f"{font_config.get_nf_variant().directory_name}-"
    if locale_suffix.startswith(nf_prefix) and font_config.family_name_compact.endswith(
        f"-{font_config.get_nf_variant().symbol}"
    ):
        return locale_suffix.removeprefix(nf_prefix)
    return locale_suffix


def resolve_cjk_meta_params(
    entry: ResolvedCJKBuildEntry,
) -> tuple[str | None, int | None]:
    if not entry.common_options.fix_meta_table:
        return None, None
    language_tag = entry.common_options.language or entry.build_config.language
    code_page_range1 = (
        entry.preset_spec.code_page_range1
        if entry.is_builtin and entry.preset_spec
        else None
    )
    return language_tag, code_page_range1


def apply_cjk_meta_table(
    font: TTFont,
    language_tag: str | None,
    code_page_range1: int | None = None,
) -> None:
    if code_page_range1 is not None:
        font.table("OS/2").ulCodePageRange1 |= code_page_range1
    if language_tag:
        set_meta_table(font, language_tag, language_tag)


def apply_cjk_names(
    font: TTFont,
    font_config: ResolvedConfig,
    locale_suffix: str,
    style_compact: str,
    narrow: bool,
) -> str:
    style_with_prefix_space, style_in_2, style_in_17, is_skip_subfamily, _ = (
        parse_style_name(style_name_compact=style_compact)
    )
    family_name = build_cjk_family_name(font_config, locale_suffix)
    postscript_prefix = build_cjk_postscript_prefix(font_config, locale_suffix)
    postscript_name = f"{postscript_prefix}-{style_compact}"
    update_font_names(
        font=font,
        font_config=font_config,
        family_name=f"{family_name}{style_with_prefix_space}",
        style_name=style_in_2,
        full_name=f"{family_name} {style_in_17}",
        postscript_name=postscript_name,
        is_skip_subfamily=is_skip_subfamily,
        preferred_family_name=family_name,
        preferred_style_name=style_in_17,
        narrow=narrow,
    )
    return postscript_name


def apply_cjk_metrics(font: TTFont, font_config: ResolvedConfig) -> None:
    font.table("OS/2").xAvgCharWidth = font_config.get_cell_width()
    adjust_line_height(font, font_config.line_height, read_vertical_metric())


def _collect_single_substitutions(
    font: TTFont,
    extra_substitutions: Sequence[FeatureSubstitution],
    full_width_glyphs: set[str],
) -> dict[str, set[str]]:
    """Collect full-width GSUB Type 1 (and Extension->Type 1) single-sub edges."""
    edges: dict[str, set[str]] = {}
    pairs = [(s.source, s.target) for s in extra_substitutions]
    if "GSUB" in font and font["GSUB"].table.LookupList is not None:
        for lookup in font["GSUB"].table.LookupList.Lookup:
            if lookup.LookupType not in (1, 7):
                continue
            for subtable in lookup.SubTable:
                actual = (
                    getattr(subtable, "ExtSubTable", None)
                    if lookup.LookupType == 7
                    else subtable
                )
                if actual is not None and getattr(actual, "LookupType", 1) == 1:
                    pairs.extend((getattr(actual, "mapping", None) or {}).items())
    for src, dst in pairs:
        if src != dst and src in full_width_glyphs and dst in full_width_glyphs:
            edges.setdefault(src, set()).add(dst)
    return edges


def resolve_narrowed_glyph_widths(
    font: TTFont,
    font_config: ResolvedConfig,
    common_options: CJKCommonBuildOptions,
    rules: Sequence[CJKNarrowedGlyphWidthRule],
    *,
    substitutions: Sequence[FeatureSubstitution] = (),
) -> dict[str, int]:
    """Resolve per-glyph custom narrowed widths for full-width CJK glyphs and alternates."""
    if not common_options.narrow or not rules:
        return {}
    match_width = 2 * font_config.glyph_width
    validate_narrowed_glyph_width_rules(rules, match_width)
    if "hmtx" not in font or not (cmap := font.getBestCmap()):
        return {}

    full_width_glyphs = {
        name for name, (w, _) in font["hmtx"].metrics.items() if w == match_width
    }
    cmap_glyphs = set(cmap.values())
    explicit_widths = {
        glyph_name: rule.width
        for rule in rules
        for codepoint, glyph_name in cmap.items()
        if glyph_name in full_width_glyphs
        and any(start <= codepoint <= end for start, end in rule.ranges)
    }
    if not explicit_widths:
        return {}

    edges = _collect_single_substitutions(font, substitutions, full_width_glyphs)
    if not edges:
        return explicit_widths

    default_width = font_config.glyph_width_cn_narrow
    alt_widths: dict[str, set[int]] = {}
    from_explicit: set[str] = set()
    queue = deque(
        (src, explicit_widths.get(src, default_width), src in explicit_widths)
        for src in edges
        if src in cmap_glyphs
    )
    while queue:
        src, width, is_explicit = queue.popleft()
        for dst in edges.get(src, ()):
            if dst in cmap_glyphs:
                continue
            widths = alt_widths.setdefault(dst, set())
            prev_len = len(widths)
            widths.add(width)
            prev_explicit = dst in from_explicit
            if is_explicit:
                from_explicit.add(dst)
            if len(widths) > prev_len or (is_explicit and not prev_explicit):
                queue.append((dst, width, is_explicit))

    resolved = dict(explicit_widths)
    for target in sorted(alt_widths):
        widths = alt_widths[target]
        if len(widths) > 1:
            width_list = ", ".join(str(w) for w in sorted(widths))
            raise ValueError(
                f"Conflicting narrowed widths for alternate glyph '{target}': {width_list}"
            )
        if target in from_explicit:
            resolved[target] = next(iter(widths))
    return resolved


def _finalize_cjk_width_metadata(
    font: TTFont,
    font_config: ResolvedConfig,
    *,
    is_nf_propo: bool,
    refresh_advance_width_max: bool = False,
) -> None:
    if refresh_advance_width_max:
        update_advance_width_max(font)
    cell_width = font_config.get_cell_width()
    grid_widths = {0, cell_width, 2 * cell_width}
    if is_nf_propo or any(
        width not in grid_widths for width, _ in font["hmtx"].metrics.values()
    ):
        if not is_nf_propo:
            logger.warning(
                "Font glyph widths do not fit the 1:2 monospace grid; "
                "marking font as proportional"
            )
        font.table("post").isFixedPitch = False
        os2 = font.table("OS/2")
        os2.panose.bProportion = 0
        os2.panose.bSpacing = 0


_SPECIAL_SCALE_NAMES = [
    "ellipsis.full",
    "quoteleft.full",
    "quoteright.full",
    "quotedblleft.full",
    "quotedblright.full",
]


def build_cjk_width_transform_spec(
    font_config: ResolvedConfig,
    common_options: CJKCommonBuildOptions,
) -> dict[str, Any] | None:
    """Return a fused Rust CJK transform config dict when width/scale changes apply."""
    width_name = font_config.get_width_name()
    scale_factor: tuple[float, float] | None = (
        common_options.scale_factor
        if common_options.scale_factor != (1.0, 1.0)
        else None
    )
    scale_punctuation_factor = common_options.scale_punctuation_factor
    has_custom_punctuation_scale = (
        scale_punctuation_factor is not None
        and scale_punctuation_factor != (scale_factor or (1.0, 1.0))
    )
    if not (
        common_options.narrow
        or width_name
        or scale_factor
        or has_custom_punctuation_scale
    ):
        return None
    target_width = (
        font_config.glyph_width_cn_narrow
        if common_options.narrow
        else 2 * font_config.get_cell_width()
    )
    return build_cjk_transform_config(
        match_width=2 * font_config.glyph_width,
        target_width=target_width,
        scale_factor=scale_factor or (1.0, 1.0),
        special_names=_SPECIAL_SCALE_NAMES,
        scale_punctuation_factor=scale_punctuation_factor,
        glyph_target_widths=None,
    )


def apply_cjk_width_transform(
    font: TTFont,
    font_config: ResolvedConfig,
    common_options: CJKCommonBuildOptions,
    glyph_target_widths: Mapping[str, int] | None = None,
    *,
    finalize_metadata: bool = True,
    skip_cjk_transform: bool = False,
) -> bool:
    width_name = font_config.get_width_name()
    match_width = 2 * font_config.glyph_width
    target_width = (
        font_config.glyph_width_cn_narrow
        if common_options.narrow
        else 2 * font_config.get_cell_width()
    )
    scale_factor: tuple[float, float] | None = (
        common_options.scale_factor
        if common_options.scale_factor != (1.0, 1.0)
        else None
    )
    scale_punctuation_factor = common_options.scale_punctuation_factor
    has_custom_punctuation_scale = (
        scale_punctuation_factor is not None
        and scale_punctuation_factor != (scale_factor or (1.0, 1.0))
    )

    is_nf_propo = font_config.get_nf_variant().suffix == "Propo"
    latin_glyphs = (
        frozenset(
            glyph_name
            for glyph_name, (width, _) in font["hmtx"].metrics.items()
            if width == font_config.glyph_width
        )
        if width_name
        else None
    )

    if not skip_cjk_transform and (
        common_options.narrow
        or width_name
        or scale_factor
        or has_custom_punctuation_scale
    ):
        if scale_factor:
            logger.debug(
                "Scale CJK glyphs: width_factor=%s, height_factor=%s",
                scale_factor[0],
                scale_factor[1],
            )
        if scale_punctuation_factor is not None:
            logger.debug(
                "Scale CJK punctuation glyphs: width_factor=%s, height_factor=%s",
                scale_punctuation_factor[0],
                scale_punctuation_factor[1],
            )
        change_glyph_width_or_scale(
            font=font,
            match_width=match_width,
            target_width=target_width,
            scale_factor=scale_factor or (1.0, 1.0),
            special_names=_SPECIAL_SCALE_NAMES,
            scale_punctuation_factor=scale_punctuation_factor,
            glyph_target_widths=glyph_target_widths,
        )

    if width_name:
        smart_change_width(
            font=font,
            target_width=font_config.get_target_width(),
            original_ref_width=font_config.glyph_width,
            scale_zero_width=False,
            target_glyphs=latin_glyphs,
        )

    if finalize_metadata:
        _finalize_cjk_width_metadata(font, font_config, is_nf_propo=is_nf_propo)
    return is_nf_propo


def verify_cjk_widths(
    font: TTFont,
    font_config: ResolvedConfig,
    file_name: str,
    skip_verify: bool,
    cjk_narrow: bool,
    expected_custom_widths: Mapping[str, int] | None = None,
) -> None:
    verify_glyph_width(
        font=font,
        expect_widths=(
            None
            if skip_verify
            else font_config.get_valid_glyph_width_list(True, cjk_narrow)
        ),
        file_name=file_name,
        custom_widths=expected_custom_widths,
    )


def postprocess_cjk_extended_static_font(
    font: TTFont,
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    style_compact: str,
    locale_suffix: str | None = None,
    *,
    skip_cjk_transform: bool = False,
) -> str:
    logger.debug(
        "Postprocess CJK static font: locale=%s, style=%s",
        entry.display_name,
        style_compact,
    )
    if entry.build_config.freeze_feature is not None:
        font_config = deepcopy(font_config)
        font_config.feature_freeze[entry.build_config.freeze_feature] = "enable"
    remove_target_glyph(font, ".1")
    postscript_name = apply_cjk_names(
        font,
        font_config,
        locale_suffix or entry.locale_name,
        style_compact,
        entry.common_options.narrow,
    )
    sync_ribbi_style_metadata(
        font,
        is_bold=is_ribbi_bold(style_compact),
        is_italic=style_compact.endswith("Italic"),
    )
    is_italic = "Italic" in style_compact
    substitutions = apply_binary_features(
        config=font_config,
        font=font,
        issue_fea_dir=OUT,
        is_italic=is_italic,
        is_cn=True,
        fea_path=str(feature_path(is_italic, True)),
        glyph_aliases=read_glyph_aliases(is_italic),
        outline_tags=frozenset(),
    )
    expected_custom_widths = resolve_narrowed_glyph_widths(
        font,
        font_config,
        entry.common_options,
        entry.build_config.narrowed_glyph_width_config,
        substitutions=substitutions,
    )
    skip_verify = apply_cjk_width_transform(
        font,
        font_config,
        entry.common_options,
        glyph_target_widths=expected_custom_widths or None,
        finalize_metadata=False,
        skip_cjk_transform=skip_cjk_transform,
    )
    apply_cjk_meta_table(font, *resolve_cjk_meta_params(entry))
    apply_cjk_metrics(font, font_config)
    outline_tags = {feature.tag for feature in CJK_FEATURES}
    if entry.build_config.freeze_feature is not None:
        outline_tags.add(entry.build_config.freeze_feature)
    apply_ttfont_substitutions(
        font,
        substitutions,
        frozenset(outline_tags),
    )
    _finalize_cjk_width_metadata(
        font,
        font_config,
        is_nf_propo=skip_verify,
        refresh_advance_width_max=True,
    )
    verify_cjk_widths(
        font,
        font_config,
        postscript_name,
        skip_verify,
        entry.common_options.narrow,
        expected_custom_widths=expected_custom_widths or None,
    )
    return postscript_name


def get_static_style_name(font_path: Path, static_file_prefix: str) -> str | None:
    prefix = f"{static_file_prefix}-"
    if not font_path.name.startswith(prefix) or font_path.suffix.lower() != ".ttf":
        return None
    return font_path.stem.removeprefix(prefix)


def get_core_static_font_styles(
    base_dir: str | Path,
    family_name_compact: str,
    target_styles: list[str] | None,
) -> list[tuple[str, Path]]:
    prefix = f"{family_name_compact}-"
    styles: list[tuple[str, Path]] = []
    for font_path in sorted(Path(base_dir).glob(f"{prefix}*.ttf")):
        style_compact = font_path.stem.removeprefix(prefix)
        if target_styles and style_compact not in target_styles:
            continue
        styles.append((style_compact, font_path))
    return styles
