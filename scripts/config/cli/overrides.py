"""Apply command-line options to the resolved build configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import argparse

    from scripts.config.base import ResolvedConfig

from scripts.cjk.config.parser import validate_script_lang_tags
from scripts.config.cjk import build_cjk_entries
from scripts.config.normalize import (
    BUILTIN_CJK_LOCALES,
    DEBUG_SKIPPED_FORMATS,
    BuiltinCJKLocaleId,
    normalize_cjk_locale_list,
    parse_line_height,
    validate_feature_names,
)
from scripts.feature.catalog import NORMAL_ENABLED_FEATURES
from scripts.utils.logging import logger


def apply_deprecated_cli_overrides(
    config: ResolvedConfig,
    args: argparse.Namespace,
    enabled_locales: set[BuiltinCJKLocaleId],
) -> None:
    """Apply public deprecated CLI aliases after their modern equivalents."""
    if args.cn_both:
        logger.warning("--cn-both is deprecated; use --cjk-both instead")
        config.behavior.use_cjk_both = True

    if args.ttf_only:
        # An explicit --format that differs from ttf is a conflict, not an override.
        if args.formats is not None and args.formats != ["ttf"]:
            raise ValueError(
                "--ttf-only conflicts with --format "
                f"{','.join(args.formats)}; use only --format"
            )
        logger.warning("--ttf-only is deprecated; use --format ttf instead")
        config.behavior.formats = ["ttf"]

    if args.cn is not None:
        if args.cn:
            logger.warning("--cn is deprecated; use --cjk cn instead")
            enabled_locales.add("cn")
        else:
            logger.warning("--no-cn is deprecated; use --cjk without cn instead")
            enabled_locales.discard("cn")

    if args.cn_narrow:
        if args.cjk_narrow is False:
            raise ValueError("--cn-narrow conflicts with --no-cjk-narrow")
        logger.warning("--cn-narrow is deprecated; use --cjk-narrow instead")
        config.cjk.common_options.narrow = True
    if args.cn_scale_factor is not None:
        if (
            args.cjk_scale_factor is not None
            and args.cjk_scale_factor != args.cn_scale_factor
        ):
            raise ValueError(
                "--cn-scale-factor conflicts with --cjk-scale-factor; "
                "use only --cjk-scale-factor"
            )
        logger.warning(
            "--cn-scale-factor is deprecated; use --cjk-scale-factor instead"
        )
        config.cjk.common_options.scale_factor = args.cn_scale_factor
    if args.cn_rebuild:
        logger.warning(
            "--cn-rebuild is deprecated; use task.py cjk --preset cn instead"
        )
        enabled_locales.add("cn")


def apply_behavior_cli(config: ResolvedConfig, args: argparse.Namespace) -> None:
    config.behavior.archive = bool(args.archive)
    config.behavior.debug = bool(args.debug)
    config.behavior.cache = bool(args.cache)
    config.behavior.least_styles = bool(args.least_styles)
    config.behavior.apply_fea_file = bool(args.apply_fea_file)
    config.behavior.qa = bool(getattr(args, "qa", False))
    if args.cjk_variable is not None:
        config.behavior.cjk_output_format = (
            "variable" if args.cjk_variable else "static"
        )
    config.behavior.use_cjk_both = bool(args.cjk_both)
    if args.formats is not None:
        config.behavior.formats = list(args.formats)


def apply_feature_cli(config: ResolvedConfig, args: argparse.Namespace) -> None:
    if args.normal:
        config.feature.normal = True
        for feature in NORMAL_ENABLED_FEATURES:
            if config.feature_freeze[feature] != "enable":
                config.feature_freeze[feature] = "enable"
                config.feature.normal_implied.append(feature)
    if args.standard_zero is not None:
        config.feature.standard_zero = bool(args.standard_zero)
    if args.legacy_thin_weight_class is not None:
        config.feature.legacy_thin_weight_class = bool(args.legacy_thin_weight_class)
    if args.feat:
        normalized_feat = [item.strip() for item in args.feat if item.strip()]
        validate_feature_names(normalized_feat, "--feat")
        config.feature.feat = normalized_feat
        for feature in normalized_feat:
            if feature in config.feature_freeze:
                config.feature_freeze[feature] = "enable"
            if feature in config.feature.normal_implied:
                config.feature.normal_implied.remove(feature)
    if args.disable_feat:
        normalized_disable = [
            item.strip() for item in args.disable_feat if item.strip()
        ]
        validate_feature_names(normalized_disable, "--disable-feat")
        config.feature.disable_feat = normalized_disable
        for feature in normalized_disable:
            if feature in config.feature_freeze:
                config.feature_freeze[feature] = "disable"
            if feature in config.feature.normal_implied:
                config.feature.normal_implied.remove(feature)
    if args.hinted is not None:
        config.feature.hinted = bool(args.hinted)
    if args.liga is not None:
        config.feature.liga = bool(args.liga)
    if args.infinite_arrow is not None:
        config.feature.infinite_arrow = bool(args.infinite_arrow)
    if args.remove_tag_liga is not None:
        config.feature.remove_tag_liga = bool(args.remove_tag_liga)
    if args.width is not None:
        config.feature.width = args.width
    if args.line_height is not None:
        config.feature.line_height = parse_line_height(args.line_height)


def apply_nerd_font_cli(config: ResolvedConfig, args: argparse.Namespace) -> None:
    if args.nf_mono is not None:
        config.nerd_font.mono = bool(args.nf_mono)
        if args.nf_mono:
            config.nerd_font.propo = False
            config.nerd_font.enable = True
    if args.nf_propo is not None:
        config.nerd_font.propo = bool(args.nf_propo)
        if args.nf_propo:
            config.nerd_font.mono = False
            config.nerd_font.enable = True
    elif config.nerd_font.propo:
        config.nerd_font.mono = False
    if args.nf_variable is not None:
        config.nerd_font.variable = bool(args.nf_variable)
        if args.nf_variable:
            config.nerd_font.enable = True
    if args.font_patcher is not None:
        config.nerd_font.use_font_patcher = bool(args.font_patcher)
        if args.font_patcher:
            config.nerd_font.enable = True
    if args.nerd_font is not None:
        config.nerd_font.enable = bool(args.nerd_font)
    if config.debug and config.nerd_font.enable:
        # --help: --debug skips Nerd Font outputs, even when NF options ask for them.
        if (
            args.nerd_font
            or args.nf_mono
            or args.nf_propo
            or args.nf_variable
            or args.font_patcher
        ):
            logger.warning("--debug skips Nerd Font outputs; ignoring the NF options")
        config.nerd_font.enable = False


def warn_ignored_generator_options(config: ResolvedConfig) -> None:
    """``--apply-fea-file`` replaces generated features, so generator options are moot."""
    if not config.behavior.apply_fea_file:
        return
    ignored = [
        option
        for active, option in (
            (config.remove_tag_liga, "--remove-tag-liga"),
            (bool(config.custom_tag), "custom_tag"),
            (not config.feature.infinite_arrow, "--no-infinite-arrow"),
            (config.feature.normal, "the Italic calt removal of --normal"),
        )
        if active
    ]
    if ignored:
        logger.warning(
            "--apply-fea-file uses the checked-in .fea files as they are; "
            "these have no effect: %s",
            ", ".join(ignored),
        )


def apply_cli_overrides(config: ResolvedConfig, args: argparse.Namespace) -> None:
    apply_behavior_cli(config, args)
    apply_feature_cli(config, args)
    apply_nerd_font_cli(config, args)
    enabled_locales = set(config.cjk.locales.builtin_enabled_locales())
    enabled_locales.update(normalize_cjk_locale_list(getattr(args, "cjk", None)))

    if args.cjk_narrow is not None:
        config.cjk.common_options.narrow = bool(args.cjk_narrow)
    cjk_lang = getattr(args, "cjk_lang", None)
    if cjk_lang is not None:
        config.cjk.common_options.language = validate_script_lang_tags(
            cjk_lang, "--cjk-lang"
        )
    if args.cjk_scale_factor is not None:
        config.cjk.common_options.scale_factor = args.cjk_scale_factor
    if args.cjk_scale_punctuation_factor is not None:
        config.cjk.common_options.scale_punctuation_factor = (
            args.cjk_scale_punctuation_factor
        )
    if args.cjk_hinted is not None:
        config.cjk.common_options.use_hinted = bool(args.cjk_hinted)

    apply_deprecated_cli_overrides(config, args, enabled_locales)

    for locale in BUILTIN_CJK_LOCALES:
        config.cjk.locales.set_builtin_enabled(locale, locale in enabled_locales)
    config.cjk.entries = build_cjk_entries(
        config.cjk.locales,
        config.cjk.common_options,
        max_cjk_width=2 * config.glyph_width,
    )

    if (
        config.nerd_font.enable
        and config.nerd_font.variable
        and config.cjk.entries
        and config.cjk_output_format != "variable"
    ):
        raise ValueError(
            "--nf-variable (nerd_font.variable) requires --cjk-variable (cjk.variable) "
            "when CJK is enabled"
        )
    if config.cjk.entries and config.cjk_output_format == "variable":
        if config.cjk.common_options.narrow:
            raise ValueError("--cjk-narrow is not supported with --cjk-variable")
        if config.cjk.common_options.scale_factor != (1.0, 1.0):
            raise ValueError("--cjk-scale-factor is not supported with --cjk-variable")
        if config.cjk.common_options.scale_punctuation_factor is not None:
            raise ValueError(
                "--cjk-scale-punctuation-factor is not supported with --cjk-variable"
            )
    if config.behavior.qa and not config.wants_format("variable"):
        raise ValueError("--qa requires variable format output")
    if (
        config.debug
        and not config.cjk.entries
        and all(
            build_format in DEBUG_SKIPPED_FORMATS for build_format in config.formats
        )
    ):
        skipped = ", ".join(DEBUG_SKIPPED_FORMATS)
        raise ValueError(
            f"--debug skips {skipped} outputs, so --format {','.join(config.formats)} "
            "would build nothing; add variable, ttf or ttf-autohint, or drop --debug"
        )
    warn_ignored_generator_options(config)
