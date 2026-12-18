from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import argparse
    from pathlib import Path

from scripts.cjk.config import (
    config_from_data,
    validate_narrowed_glyph_width_rules,
)
from scripts.cjk.presets import build_preset_config, get_preset
from scripts.config.base import (
    BUILTIN_CJK_LOCALES,
    BuiltinCJKLocaleId,
    CJKBuildSelection,
    CJKCommonBuildOptions,
    CJKLocaleSelection,
    CustomCJKEntryConfig,
    ResolvedCJKBuildEntry,
    ResolvedConfig,
    parse_scale_factor,
)
from scripts.feature.compiler import normal_enabled_features
from scripts.utils.logging import logger


def require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def require_string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{field} must be an array of strings")
    return list(value)


def apply_legacy_cn_config(
    selection: CJKBuildSelection,
    legacy_cn: dict[str, Any] | None,
) -> None:
    """Apply the supported top-level ``cn`` configuration compatibility input."""
    if not isinstance(legacy_cn, dict):
        return

    if "enable" in legacy_cn and require_bool(legacy_cn["enable"], "cn.enable"):
        selection.locales.cn = True
    for key in (
        "with_nerd_font",
        "fix_meta_table",
        "clean_cache",
        "narrow",
        "use_hinted",
    ):
        if key in legacy_cn:
            setattr(
                selection.common_options,
                key,
                require_bool(legacy_cn[key], f"cn.{key}"),
            )
    if "scale_factor" in legacy_cn:
        selection.common_options.scale_factor = parse_scale_factor(
            legacy_cn["scale_factor"]
        )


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
        logger.warning("--cn is deprecated; use --cjk cn instead")
        if args.cn:
            enabled_locales.add("cn")
        else:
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
        config.feature.feat = list(args.feat)
        for feature in args.feat:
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
    if args.nerd_font is not None:
        config.nerd_font.enable = bool(args.nerd_font)
    if args.font_patcher:
        config.nerd_font.use_font_patcher = True


def resolve_cjk_locales(
    raw_cjk: dict[str, Any] | None,
    project_root: Path,
) -> CJKLocaleSelection:
    selection = CJKLocaleSelection()
    if not isinstance(raw_cjk, dict):
        return selection

    raw_locales = raw_cjk.get("locales")
    if not isinstance(raw_locales, dict):
        return selection

    for locale in BUILTIN_CJK_LOCALES:
        enabled = False
        if locale in raw_locales:
            enabled = require_bool(raw_locales[locale], f"cjk.locales.{locale}")
        selection.set_builtin_enabled(locale, enabled)

    raw_custom = raw_locales.get("custom", [])
    if not isinstance(raw_custom, list):
        raise ValueError(
            f"cjk.locales.custom must be a list, got {type(raw_custom).__name__}"
        )
    for index, raw_entry in enumerate(raw_custom):
        if not isinstance(raw_entry, dict):
            raise ValueError(
                f"cjk.locales.custom[{index}] must be an object, "
                f"got {type(raw_entry).__name__}"
            )
        entry_data = dict(raw_entry)
        raw_enable = entry_data.pop("enable", True)
        enable = require_bool(raw_enable, f"cjk.locales.custom[{index}].enable")
        selection.custom.append(
            CustomCJKEntryConfig(
                enable=enable,
                build_config=config_from_data(entry_data, project_root),
            )
        )

    return selection


def resolve_cjk_common_options(
    raw_cjk: dict[str, Any] | None,
) -> CJKCommonBuildOptions:
    options = CJKCommonBuildOptions()
    if not isinstance(raw_cjk, dict):
        return options

    for key in (
        "with_nerd_font",
        "fix_meta_table",
        "clean_cache",
        "narrow",
        "use_hinted",
    ):
        if key in raw_cjk:
            setattr(options, key, require_bool(raw_cjk[key], f"cjk.{key}"))
    if "scale_factor" in raw_cjk:
        options.scale_factor = parse_scale_factor(raw_cjk["scale_factor"])
    if "scale_punctuation_factor" in raw_cjk:
        raw_punctuation_scale = raw_cjk["scale_punctuation_factor"]
        options.scale_punctuation_factor = (
            None
            if raw_punctuation_scale is None
            else parse_scale_factor(raw_punctuation_scale)
        )
    return options


def build_cjk_entries(
    locale_selection: CJKLocaleSelection,
    common_options: CJKCommonBuildOptions,
    *,
    max_cjk_width: int,
) -> list[ResolvedCJKBuildEntry]:
    entries: list[ResolvedCJKBuildEntry] = []
    used_entry_ids: set[str] = set()
    used_locale_names: set[str] = set()

    for preset_id in locale_selection.builtin_enabled_locales():
        preset_spec = get_preset(preset_id)
        preset_config = build_preset_config(preset_id)
        entries.append(
            ResolvedCJKBuildEntry(
                entry_id=preset_id,
                locale_name=preset_config.locale_name,
                build_config=preset_config,
                common_options=replace(common_options),
                is_builtin=True,
                preset_id=preset_id,
                preset_spec=preset_spec,
            )
        )

    for custom_entry in locale_selection.custom:
        if not custom_entry.enable:
            continue
        locale_name = custom_entry.build_config.locale_name
        entries.append(
            ResolvedCJKBuildEntry(
                entry_id=f"custom:{locale_name.lower()}",
                locale_name=locale_name,
                build_config=custom_entry.build_config,
                common_options=replace(common_options),
                is_builtin=False,
            )
        )

    for entry in entries:
        locale_key = entry.locale_name.lower()
        if entry.entry_id in used_entry_ids:
            raise ValueError(f"Duplicate CJK build entry id: {entry.entry_id}")
        if locale_key in used_locale_names:
            raise ValueError(
                f"Duplicate CJK locale_name detected in build entries: {entry.locale_name}"
            )
        if entry.build_config.narrowed_glyph_width_config:
            validate_narrowed_glyph_width_rules(
                entry.build_config.narrowed_glyph_width_config,
                max_cjk_width,
            )
        used_entry_ids.add(entry.entry_id)
        used_locale_names.add(locale_key)

    return entries


def resolve_cjk_selection(
    raw_cjk: dict[str, Any] | None,
    legacy_cn: dict[str, Any] | None,
    project_root: Path,
    *,
    max_cjk_width: int,
) -> CJKBuildSelection:
    selection = CJKBuildSelection(
        locales=resolve_cjk_locales(raw_cjk, project_root),
        common_options=resolve_cjk_common_options(raw_cjk),
    )
    apply_legacy_cn_config(selection, legacy_cn)
    selection.entries = build_cjk_entries(
        selection.locales,
        selection.common_options,
        max_cjk_width=max_cjk_width,
    )
    return selection
