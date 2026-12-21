from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import argparse

from scripts.cjk.config import validate_script_lang_tags
from scripts.config.base import (
    BUILTIN_CJK_LOCALES,
    BuiltinCJKLocaleId,
    ResolvedConfig,
)
from scripts.config.cjk import build_cjk_entries
from scripts.config.normalize import normalize_cjk_locale_list
from scripts.feature.compiler import normal_enabled_features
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
        logger.warning("--cn-narrow is deprecated; use --cjk-narrow instead")
        config.cjk.common_options.narrow = True
    if args.cn_scale_factor is not None:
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
    config.behavior.cleanup = bool(getattr(args, "cleanup", False))
    config.behavior.debug = bool(args.debug)
    config.behavior.cache = bool(args.cache)
    config.behavior.least_styles = bool(args.least_styles)
    config.behavior.apply_fea_file = bool(args.apply_fea_file)
    config.behavior.googlefonts = bool(getattr(args, "googlefonts", False))
    config.behavior.qa = bool(getattr(args, "qa", False))
    if args.cjk_variable:
        config.behavior.cjk_output_format = "variable"
    config.behavior.use_cjk_both = bool(args.cjk_both)
    if args.formats is not None:
        config.behavior.formats = list(args.formats)


def apply_feature_cli(config: ResolvedConfig, args: argparse.Namespace) -> None:
    if args.normal:
        config.feature.normal = True
        for feature in normal_enabled_features:
            config.feature_freeze[feature] = "enable"
    if args.standard_zero:
        config.feature.standard_zero = True
    if args.legacy_thin_weight_class:
        config.feature.legacy_thin_weight_class = True
    if args.feat:
        normalized_feat = [item.strip() for item in args.feat if item.strip()]
        config.feature.feat = normalized_feat
        for feature in normalized_feat:
            if feature in config.feature_freeze:
                config.feature_freeze[feature] = "enable"
    if args.hinted is not None:
        config.feature.hinted = bool(args.hinted)
    if args.liga is not None:
        config.feature.liga = bool(args.liga)
    if args.infinite_arrow is not None:
        config.feature.infinite_arrow = bool(args.infinite_arrow)
    if args.remove_tag_liga:
        config.feature.remove_tag_liga = True
    if args.width is not None:
        config.feature.width = args.width
    if args.line_height is not None:
        config.feature.line_height = float(args.line_height)


def apply_nerd_font_cli(config: ResolvedConfig, args: argparse.Namespace) -> None:
    if config.debug:
        config.nerd_font.enable = False
    if args.nf_mono:
        config.nerd_font.mono = True
        config.nerd_font.propo = False
        config.nerd_font.enable = True
    if args.nf_propo:
        config.nerd_font.propo = True
        config.nerd_font.mono = False
        config.nerd_font.enable = True
    elif config.nerd_font.propo:
        config.nerd_font.mono = False
    if args.nf_variable:
        config.nerd_font.variable = True
        config.nerd_font.enable = True
    if args.font_patcher:
        config.nerd_font.use_font_patcher = True
        config.nerd_font.enable = True
    if args.nerd_font is not None:
        config.nerd_font.enable = bool(args.nerd_font)


def apply_cli_overrides(config: ResolvedConfig, args: argparse.Namespace) -> None:
    apply_behavior_cli(config, args)
    if config.behavior.googlefonts:
        _validate_googlefonts_cli_conflicts(args)
    apply_feature_cli(config, args)
    apply_nerd_font_cli(config, args)
    enabled_locales = set(config.cjk.locales.builtin_enabled_locales())
    enabled_locales.update(normalize_cjk_locale_list(getattr(args, "cjk", None)))

    if args.cjk_narrow:
        config.cjk.common_options.narrow = True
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

    if config.behavior.googlefonts:
        config.behavior.formats = ["variable", "ttf", "otf"]
        config.behavior.cjk_output_format = "static"
        config.behavior.use_cjk_both = False
        config.nerd_font.enable = False
        config.feature.hinted = False
        enabled_locales.clear()

    for locale in BUILTIN_CJK_LOCALES:
        config.cjk.locales.set_builtin_enabled(locale, locale in enabled_locales)
    if config.behavior.googlefonts:
        config.cjk.entries = []
        config.cjk.locales.custom = [
            entry for entry in config.cjk.locales.custom if not entry.enable
        ]
    else:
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
            "nerd_font.variable requires cjk.variable=true when CJK is enabled"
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


def _validate_googlefonts_cli_conflicts(args: argparse.Namespace) -> None:
    formats = getattr(args, "formats", None)
    if formats is not None and set(formats) != {"variable", "ttf", "otf"}:
        raise ValueError("--googlefonts cannot be combined with conflicting --format")
    if getattr(args, "ttf_only", False):
        raise ValueError("--googlefonts cannot be combined with --ttf-only")
    if getattr(args, "hinted", None) is True:
        raise ValueError("--googlefonts cannot be combined with --hinted")
    if getattr(args, "nerd_font", None) is True or any(
        bool(getattr(args, attr, False))
        for attr in ("nf_mono", "nf_propo", "nf_variable", "font_patcher")
    ):
        raise ValueError("--googlefonts cannot be combined with Nerd Font CLI options")
    if any(
        (
            bool(getattr(args, "cjk", None)),
            bool(getattr(args, "cjk_variable", None)),
            bool(getattr(args, "cjk_narrow", False)),
            getattr(args, "cjk_lang", None) is not None,
            getattr(args, "cjk_scale_factor", None) is not None,
            getattr(args, "cjk_scale_punctuation_factor", None) is not None,
            bool(getattr(args, "cjk_both", False)),
            getattr(args, "cjk_hinted", None) is True,
            getattr(args, "cn", None) is True,
            bool(getattr(args, "cn_narrow", False)),
            getattr(args, "cn_scale_factor", None) is not None,
            bool(getattr(args, "cn_both", False)),
            bool(getattr(args, "cn_rebuild", False)),
        )
    ):
        raise ValueError("--googlefonts cannot be combined with CJK CLI options")
