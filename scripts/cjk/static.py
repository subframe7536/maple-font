from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.feature.apply import apply_binary_features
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


def _resolve_narrowed_glyph_widths(
    font: TTFont,
    rules: Sequence[CJKNarrowedGlyphWidthRule],
) -> dict[str, int]:
    """Map glyph names to custom narrowed widths; later rules override earlier ones."""
    if not rules:
        return {}
    cmap = font.getBestCmap() or {}
    if not cmap:
        return {}
    sorted_cmap = sorted(cmap.items())
    glyph_widths: dict[str, int] = {}
    for rule in rules:
        for codepoint, glyph_name in sorted_cmap:
            if any(start <= codepoint <= end for start, end in rule.ranges):
                glyph_widths[glyph_name] = rule.width
    return glyph_widths


def _is_font_proportional(
    font: TTFont,
    font_config: ResolvedConfig,
    *,
    is_nf_propo: bool,
) -> bool:
    if is_nf_propo:
        return True
    cell_width = (
        font_config.get_target_width()
        if font_config.get_width_name()
        else font_config.glyph_width
    )
    grid_widths = {0, cell_width, 2 * cell_width}
    return any(width not in grid_widths for width, _ in font["hmtx"].metrics.values())


def _apply_custom_cjk_scale_or_narrow(
    font: TTFont,
    font_config: ResolvedConfig,
    target_width: int,
    scale_factor: tuple[float, float] | None,
    scale_punctuation_factor: tuple[float, float] | None,
    special_scale_names: list[str],
    glyph_target_widths: Mapping[str, int] | None = None,
) -> None:
    match_width = 2 * font_config.glyph_width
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
) -> bool:
    width_name = font_config.get_width_name()
    target_width = (
        font_config.glyph_width_cn_narrow
        if common_options.narrow
        else 2 * font_config.get_target_width()
        if width_name
        else 2 * font_config.glyph_width
    )
    glyph_target_widths = (
        _resolve_narrowed_glyph_widths(font, narrowed_glyph_width_config)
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
    latin_glyphs = (
        frozenset(
            glyph_name
            for glyph_name, (width, _) in font["hmtx"].metrics.items()
            if width == font_config.glyph_width
        )
        if width_name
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
            font_config=font_config,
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

    return is_nf_propo


def verify_cjk_widths(
    font: TTFont,
    font_config: ResolvedConfig,
    file_name: str,
    skip_verify: bool,
    cjk_narrow: bool,
    narrowed_glyph_width_config: Sequence[CJKNarrowedGlyphWidthRule] = (),
) -> None:
    if skip_verify:
        return
    expect_widths = font_config.get_valid_glyph_width_list(True, cjk_narrow)
    glyph_target_widths = (
        _resolve_narrowed_glyph_widths(font, narrowed_glyph_width_config)
        if cjk_narrow and narrowed_glyph_width_config
        else {}
    )
    if not glyph_target_widths:
        verify_glyph_width(
            font=font,
            expect_widths=expect_widths,
            file_name=file_name,
        )
        return

    cell_width = (
        font_config.get_target_width()
        if font_config.get_width_name()
        else font_config.glyph_width
    )
    base_expected = tuple(expect_widths)
    unexpected: list[tuple[str, int, tuple[int, ...]]] = []
    for name in font.getGlyphNames():
        width, _ = font["hmtx"][name]
        custom_width = glyph_target_widths.get(name)
        allowed = (
            (0, cell_width, custom_width) if custom_width is not None else base_expected
        )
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
    skip_verify = apply_cjk_width_transform(
        font,
        font_config,
        entry.common_options,
        entry.build_config.narrowed_glyph_width_config,
    )
    language_tag, code_page_range1 = resolve_cjk_meta_params(entry)
    if language_tag or code_page_range1 is not None:
        apply_cjk_meta_table(font, language_tag, code_page_range1)
    apply_cjk_metrics(font, font_config, runtime_context)
    apply_binary_features(
        config=font_config,
        font=font,
        issue_fea_dir=runtime_context.output_dir,
        is_italic="Italic" in style_compact,
        is_cn=True,
        fea_path=runtime_context.feature_file_path("Italic" in style_compact, True),
        outline_tags=frozenset(feature.tag for feature in CJK_FEATURES),
    )
    verify_cjk_widths(
        font,
        font_config,
        postscript_name,
        skip_verify,
        entry.common_options.narrow,
        narrowed_glyph_width_config=entry.build_config.narrowed_glyph_width_config,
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
