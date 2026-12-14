from __future__ import annotations

from collections import deque
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

from scripts.cjk.config import validate_narrowed_glyph_width_rules
from scripts.feature.apply import (
    FeatureSubstitution,
    apply_ttfont_substitutions,
    prepare_feature_source,
)
from scripts.feature.compiler import CJK_FEATURES
from scripts.font_ops.glyph_transform import (
    change_glyph_width_or_scale,
    smart_change_width,
)
from scripts.font_ops.metadata import set_meta_table, sync_ribbi_style_metadata
from scripts.font_ops.metrics import adjust_line_height, verify_glyph_width
from scripts.font_ops.names import (
    is_ribbi_bold,
    parse_style_name,
    update_font_names,
)
from scripts.font_ops.opentype import remove_target_glyph
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from scripts.cjk.config import CJKNarrowedGlyphWidthRule
    from scripts.config.base import (
        CJKCommonBuildOptions,
        ResolvedCJKBuildEntry,
        ResolvedConfig,
    )
    from scripts.config.runtime import BuildRuntimeContext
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
        font.table("OS/2").ulCodePageRange1 = code_page_range1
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


def apply_cjk_metrics(
    font: TTFont,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> None:
    font.table("OS/2").xAvgCharWidth = font_config.get_target_width()
    adjust_line_height(
        font, font_config.line_height, runtime_context.resolved_vertical_metric
    )


def _collect_single_substitutions(
    font: TTFont,
    extra_substitutions: Sequence[FeatureSubstitution] = (),
) -> dict[str, set[str]]:
    """Collect single-substitution edges (source -> targets) from GSUB and frozen rules."""
    edges: dict[str, set[str]] = {}
    if "GSUB" in font:
        gsub = font["GSUB"].table
        if gsub.LookupList is not None:
            for lookup in gsub.LookupList.Lookup:
                if lookup.LookupType not in (1, 7):
                    continue
                for subtable in lookup.SubTable:
                    actual = (
                        getattr(subtable, "ExtSubTable", None)
                        if lookup.LookupType == 7
                        else subtable
                    )
                    if actual is None or getattr(actual, "LookupType", 1) != 1:
                        continue
                    mapping = getattr(actual, "mapping", None)
                    if not mapping:
                        continue
                    for source, target in mapping.items():
                        if source != target:
                            edges.setdefault(source, set()).add(target)
    for substitution in extra_substitutions:
        if substitution.source != substitution.target:
            edges.setdefault(substitution.source, set()).add(substitution.target)
    return edges


def _resolve_narrowed_glyph_widths(
    font: TTFont,
    rules: Sequence[CJKNarrowedGlyphWidthRule],
    *,
    default_target_width: int | None = None,
    match_width: int | None = None,
    substitutions: Sequence[FeatureSubstitution] = (),
) -> dict[str, int]:
    """Map glyph names (and GSUB single-sub alternates) to custom narrowed widths."""
    if not rules:
        return {}
    cmap = font.getBestCmap() or {}
    if not cmap:
        return {}
    glyph_widths: dict[str, int] = {}
    for rule in rules:
        for codepoint, glyph_name in cmap.items():
            if any(start <= codepoint <= end for start, end in rule.ranges):
                glyph_widths[glyph_name] = rule.width
    if not glyph_widths:
        return {}

    edges = _collect_single_substitutions(font, substitutions)
    if not edges:
        return glyph_widths

    reverse_edges: dict[str, set[str]] = {}
    for source, targets in edges.items():
        for target in targets:
            reverse_edges.setdefault(target, set()).add(source)

    hmtx_metrics = font["hmtx"].metrics if "hmtx" in font else {}
    queue = deque(glyph_widths)
    while queue:
        source = queue.popleft()
        width = glyph_widths[source]
        for target in edges.get(source, ()):
            existing = glyph_widths.get(target)
            if existing is not None:
                if existing != width:
                    raise ValueError(
                        f"Conflicting narrowed widths for alternate glyph '{target}': "
                        f"{existing} vs {width} (from '{source}')"
                    )
                continue
            if default_target_width is not None and width != default_target_width:
                for peer in reverse_edges.get(target, ()):
                    if peer == source or peer in glyph_widths:
                        continue
                    if match_width is None or (
                        peer in hmtx_metrics and hmtx_metrics[peer][0] == match_width
                    ):
                        raise ValueError(
                            f"Conflicting narrowed widths for shared alternate glyph "
                            f"'{target}': '{source}' requires {width}, while '{peer}' "
                            f"uses default width {default_target_width}"
                        )
            glyph_widths[target] = width
            queue.append(target)

    return glyph_widths


def _is_font_proportional(
    font: TTFont,
    font_config: ResolvedConfig,
    *,
    is_nf_propo: bool,
) -> bool:
    if is_nf_propo:
        return True
    cell_width = font_config.get_cell_width()
    grid_widths = {0, cell_width, 2 * cell_width}
    return any(width not in grid_widths for width, _ in font["hmtx"].metrics.values())


def _finalize_cjk_width_metadata(
    font: TTFont,
    font_config: ResolvedConfig,
    *,
    is_nf_propo: bool,
    refresh_advance_width_max: bool = False,
) -> None:
    if (
        refresh_advance_width_max
        and "hhea" in font
        and "hmtx" in font
        and font["hmtx"].metrics
    ):
        font.table("hhea").advanceWidthMax = max(
            advance for advance, _ in font["hmtx"].metrics.values()
        )
    if _is_font_proportional(font, font_config, is_nf_propo=is_nf_propo):
        if not is_nf_propo:
            logger.warning(
                "Font glyph widths do not fit the 1:2 monospace grid; "
                "marking font as proportional"
            )
        font.table("post").isFixedPitch = False
        os2 = font.table("OS/2")
        os2.panose.bProportion = 0
        os2.panose.bSpacing = 0


def _apply_custom_cjk_scale_or_narrow(
    font: TTFont,
    match_width: int,
    target_width: int,
    scale_factor: tuple[float, float] | None,
    scale_punctuation_factor: tuple[float, float] | None,
    special_scale_names: list[str],
    glyph_target_widths: Mapping[str, int] | None = None,
) -> None:
    resolved_scale = scale_factor or (1.0, 1.0)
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
        scale_factor=resolved_scale,
        special_names=special_scale_names,
        scale_punctuation_factor=scale_punctuation_factor,
        glyph_target_widths=glyph_target_widths,
    )


def apply_cjk_width_transform(
    font: TTFont,
    font_config: ResolvedConfig,
    common_options: CJKCommonBuildOptions,
    narrowed_glyph_width_config: Sequence[CJKNarrowedGlyphWidthRule] = (),
    *,
    substitutions: Sequence[FeatureSubstitution] = (),
    expected_custom_widths: dict[str, int] | None = None,
) -> bool:
    width_name = font_config.get_width_name()
    match_width = 2 * font_config.glyph_width
    target_width = (
        font_config.glyph_width_cn_narrow
        if common_options.narrow
        else 2 * font_config.get_cell_width()
    )
    if common_options.narrow and narrowed_glyph_width_config:
        validate_narrowed_glyph_width_rules(narrowed_glyph_width_config, match_width)
    glyph_target_widths = (
        _resolve_narrowed_glyph_widths(
            font,
            narrowed_glyph_width_config,
            default_target_width=target_width,
            match_width=match_width,
            substitutions=substitutions,
        )
        if common_options.narrow and narrowed_glyph_width_config
        else None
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
    special_scale_names = [
        "ellipsis.full",
        "quoteleft.full",
        "quoteright.full",
        "quotedblleft.full",
        "quotedblright.full",
    ]

    is_nf_propo = font_config.get_nf_variant().suffix == "Propo"
    hmtx_metrics = font["hmtx"].metrics if (width_name or glyph_target_widths) else None
    if expected_custom_widths is not None:
        expected_custom_widths.clear()
        if glyph_target_widths and hmtx_metrics is not None:
            expected_custom_widths.update(
                {
                    glyph_name: custom_width
                    for glyph_name, custom_width in glyph_target_widths.items()
                    if glyph_name in hmtx_metrics
                    and hmtx_metrics[glyph_name][0] == match_width
                }
            )
    latin_glyphs = (
        frozenset(
            glyph_name
            for glyph_name, (width, _) in hmtx_metrics.items()
            if width == font_config.glyph_width
        )
        if width_name and hmtx_metrics is not None
        else None
    )

    if (
        common_options.narrow
        or width_name
        or scale_factor
        or has_custom_punctuation_scale
    ):
        _apply_custom_cjk_scale_or_narrow(
            font=font,
            match_width=match_width,
            target_width=target_width,
            scale_factor=scale_factor,
            scale_punctuation_factor=scale_punctuation_factor,
            special_scale_names=special_scale_names,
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

    _finalize_cjk_width_metadata(font, font_config, is_nf_propo=is_nf_propo)
    return is_nf_propo


def verify_cjk_widths(
    font: TTFont,
    font_config: ResolvedConfig,
    file_name: str,
    skip_verify: bool,
    cjk_narrow: bool,
    narrowed_glyph_width_config: Sequence[CJKNarrowedGlyphWidthRule] = (),
    *,
    expected_custom_widths: Mapping[str, int] | None = None,
) -> None:
    custom_widths: Mapping[str, int]
    if expected_custom_widths is not None:
        custom_widths = expected_custom_widths
    elif cjk_narrow and narrowed_glyph_width_config:
        custom_widths = _resolve_narrowed_glyph_widths(
            font,
            narrowed_glyph_width_config,
            default_target_width=font_config.glyph_width_cn_narrow,
        )
    else:
        custom_widths = {}

    if skip_verify and not custom_widths:
        return

    if not skip_verify and not custom_widths:
        verify_glyph_width(
            font=font,
            expect_widths=font_config.get_valid_glyph_width_list(True, cjk_narrow),
            file_name=file_name,
        )
        return

    hmtx_metrics = font["hmtx"].metrics
    unexpected: list[tuple[str, int, tuple[int, ...]]] = []
    if skip_verify:
        for name, target_width in custom_widths.items():
            if name in hmtx_metrics and hmtx_metrics[name][0] != target_width:
                unexpected.append((name, hmtx_metrics[name][0], (target_width,)))
    else:
        base_expected = tuple(font_config.get_valid_glyph_width_list(True, cjk_narrow))
        for name in font.getGlyphNames():
            width, _ = hmtx_metrics[name]
            custom_width = custom_widths.get(name)
            allowed = (custom_width,) if custom_width is not None else base_expected
            if width not in allowed:
                unexpected.append((name, width, allowed))

    if not unexpected:
        logger.debug("Verified glyph widths: file=%s", file_name)
        return

    unexpected_glyphs = "\n".join(
        f"{name}  =>  {width} (expected one of {list(allowed)})"
        for name, width, allowed in unexpected
    )
    raise Exception(
        f"{file_name or 'The font'} contains glyphs with unexpected advance widths.\n"
        f"{unexpected_glyphs}"
    )


def postprocess_cjk_extended_static_font(
    font: TTFont,
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    style_compact: str,
    locale_suffix: str | None = None,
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
    prepared_features = prepare_feature_source(
        font_config,
        glyph_names=tuple(font.getGlyphOrder()),
        issue_fea_dir=runtime_context.output_dir,
        is_italic=is_italic,
        is_cn=True,
        fea_path=runtime_context.feature_file_path(is_italic, True),
    )
    if prepared_features.source:
        addOpenTypeFeaturesFromString(font, prepared_features.source)
    expected_custom_widths: dict[str, int] = {}
    skip_verify = apply_cjk_width_transform(
        font,
        font_config,
        entry.common_options,
        entry.build_config.narrowed_glyph_width_config,
        substitutions=prepared_features.substitutions,
        expected_custom_widths=expected_custom_widths,
    )
    language_tag, code_page_range1 = resolve_cjk_meta_params(entry)
    if language_tag or code_page_range1 is not None:
        apply_cjk_meta_table(font, language_tag, code_page_range1)
    apply_cjk_metrics(font, font_config, runtime_context)
    applied_substitutions = apply_ttfont_substitutions(
        font,
        prepared_features.substitutions,
        frozenset(feature.tag for feature in CJK_FEATURES),
    )
    if applied_substitutions:
        for substitution in applied_substitutions:
            if substitution.target in expected_custom_widths:
                expected_custom_widths[substitution.source] = expected_custom_widths[
                    substitution.target
                ]
            else:
                expected_custom_widths.pop(substitution.source, None)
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
        narrowed_glyph_width_config=entry.build_config.narrowed_glyph_width_config,
        expected_custom_widths=expected_custom_widths,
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
