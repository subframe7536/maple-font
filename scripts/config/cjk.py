from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

from scripts.cjk.config.parser import (
    config_from_data,
    validate_narrowed_glyph_width_rules,
)
from scripts.cjk.presets import build_preset_config, get_preset
from scripts.config.base import (
    CJKBuildSelection,
    CJKCommonBuildOptions,
    CJKLocaleSelection,
    CustomCJKEntryConfig,
    ResolvedCJKBuildEntry,
)
from scripts.config.normalize import (
    BUILTIN_CJK_LOCALES,
    require_bool,
    require_scale_factor,
)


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
        selection.common_options.scale_factor = require_scale_factor(
            legacy_cn["scale_factor"], "cn.scale_factor"
        )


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
        options.scale_factor = require_scale_factor(
            raw_cjk["scale_factor"], "cjk.scale_factor"
        )
    if "scale_punctuation_factor" in raw_cjk:
        raw_punctuation_scale = raw_cjk["scale_punctuation_factor"]
        options.scale_punctuation_factor = (
            None
            if raw_punctuation_scale is None
            else require_scale_factor(
                raw_punctuation_scale, "cjk.scale_punctuation_factor"
            )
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
