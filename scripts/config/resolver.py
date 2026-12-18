from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.cjk.config import validate_script_lang_tags
from scripts.config.base import (
    BUILTIN_CJK_LOCALES,
    WIDTH_MAP,
    BuildBehaviorConfig,
    BuildIdentityConfig,
    BuildMetricsConfig,
    CJKBuildSelection,
    CJKCommonBuildOptions,
    CJKLocaleSelection,
    FeatureBuildConfig,
    NerdFontBuildConfig,
    ResolvedCJKBuildEntry,
    ResolvedConfig,
    default_feature_freeze,
    default_weight_mapping,
    normalize_build_formats,
    normalize_cjk_locale_list,
    normalize_cjk_output_format,
    parse_codepoint_alias,
)
from scripts.config.overrides import (
    apply_behavior_cli,
    apply_deprecated_cli_overrides,
    apply_feature_cli,
    apply_nerd_font_cli,
    build_cjk_entries,
    require_bool,
    require_string_list,
    resolve_cjk_common_options,
    resolve_cjk_locales,
    resolve_cjk_selection,
)
from scripts.utils.logging import logger
from scripts.utils.version import font_version_for_core, parse_font_version


class BuildConfigResolver:
    def __init__(self, project_root: str | Path = ".", version_tag: str = "v7.9"):
        self.project_root = Path(project_root)
        self.version_tag = version_tag

    def load_defaults(self) -> ResolvedConfig:
        config = ResolvedConfig(
            behavior=BuildBehaviorConfig(),
            feature=FeatureBuildConfig(),
            nerd_font=NerdFontBuildConfig(),
            cjk=CJKBuildSelection(),
            identity=BuildIdentityConfig(),
            metrics=BuildMetricsConfig(
                weight_mapping=default_weight_mapping(),
            ),
            feature_freeze=default_feature_freeze(),
        )
        self._apply_identity(config)
        return config

    def resolve(self, args) -> ResolvedConfig:
        config = self.resolve_project_config()
        self._apply_cli_overrides(config, args)
        self._apply_identity(config)
        return config

    def resolve_project_config(self) -> ResolvedConfig:
        """Resolve project defaults and JSON configuration without CLI overrides."""
        config = self.load_defaults()
        self._apply_json_config(config)
        self._apply_identity(config)
        return config

    def _config_path(self) -> Path:
        return self.project_root / "config.json"

    def _apply_json_config(self, config: ResolvedConfig) -> None:
        data = self._read_json_config()
        if data is None:
            return

        self._apply_identity_json_config(config, data)
        self._apply_metrics_json_config(config, data)
        self._apply_feature_json_config(config, data)
        self._apply_behavior_json_config(config, data)
        self._apply_nerd_font_json_config(config, data)
        config.cjk = self._resolve_cjk_selection(
            data.get("cjk"),
            data.get("cn"),
            max_cjk_width=2 * config.glyph_width,
        )

    def _read_json_config(self) -> dict[str, Any] | None:
        config_path = self._config_path()
        if not config_path.exists():
            logger.warning(
                "Config file not found; using defaults: path=%s", config_path
            )
            return None
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON in config file: {config_path}") from error
        if not isinstance(data, dict):
            raise ValueError(f"Config file must contain a JSON object: {config_path}")
        return data

    def _apply_identity_json_config(
        self,
        config: ResolvedConfig,
        data: dict[str, Any],
    ) -> None:
        if "family_name" in data:
            config.identity.base_family_name = str(data["family_name"])
        if "font_version" in data:
            font_version = data["font_version"]
            if not isinstance(font_version, str):
                raise ValueError("font_version must be a string")
            try:
                parse_font_version(font_version)
            except ValueError as error:
                raise ValueError(f"Invalid font_version: {font_version}") from error
            config.identity.font_version = font_version

    def _apply_metrics_json_config(
        self,
        config: ResolvedConfig,
        data: dict[str, Any],
    ) -> None:
        if "pool_size" in data:
            config.metrics.pool_size = int(data["pool_size"])
        if "ttfautohint_param" in data:
            config.metrics.ttfautohint_param = dict(data["ttfautohint_param"])
        if "github_mirror" in data:
            config.metrics.github_mirror = str(data["github_mirror"])
        if "weight_mapping" in data:
            config.metrics.weight_mapping = {
                **config.metrics.weight_mapping,
                **dict(data["weight_mapping"]),
            }
        if "codepoint_alias" in data:
            config.metrics.codepoint_alias = parse_codepoint_alias(
                data["codepoint_alias"]
            )

    def _apply_feature_json_config(
        self,
        config: ResolvedConfig,
        data: dict[str, Any],
    ) -> None:
        if "use_hinted" in data:
            config.feature.hinted = require_bool(data["use_hinted"], "use_hinted")
        if "standard_zero" in data:
            config.feature.standard_zero = require_bool(
                data["standard_zero"], "standard_zero"
            )
        if "legacy_thin_weight_class" in data:
            config.feature.legacy_thin_weight_class = require_bool(
                data["legacy_thin_weight_class"], "legacy_thin_weight_class"
            )
        if "ligature" in data:
            config.feature.liga = require_bool(data["ligature"], "ligature")
        if "infinite_arrow" in data:
            config.feature.infinite_arrow = require_bool(
                data["infinite_arrow"],
                "infinite_arrow",
            )
        if "line_height" in data:
            config.feature.line_height = float(data["line_height"])
        if "width" in data:
            width = str(data["width"])
            if width not in WIDTH_MAP:
                choices = ", ".join(WIDTH_MAP)
                raise ValueError(f"width must be one of: {choices}")
            config.feature.width = width
        if "remove_tag_liga" in data:
            config.feature.remove_tag_liga = require_bool(
                data["remove_tag_liga"], "remove_tag_liga"
            )
        if "feature_freeze" in data:
            raw_feature_freeze = data["feature_freeze"]
            if not isinstance(raw_feature_freeze, dict):
                raise ValueError("feature_freeze must be an object")
            for feature, value in raw_feature_freeze.items():
                if value not in ("ignore", "disable", "enable"):
                    raise ValueError(
                        f"feature_freeze.{feature} must be one of: "
                        "ignore, disable, enable"
                    )
            config.feature_freeze.update(raw_feature_freeze)

    def _apply_behavior_json_config(
        self,
        config: ResolvedConfig,
        data: dict[str, Any],
    ) -> None:
        if "formats" in data:
            config.behavior.formats = normalize_build_formats(data["formats"])
        raw_cjk = data.get("cjk")
        if isinstance(raw_cjk, dict) and "variable" in raw_cjk:
            cjk_variable = require_bool(raw_cjk["variable"], "cjk.variable")
            config.behavior.cjk_output_format = normalize_cjk_output_format(
                "variable" if cjk_variable else "static"
            )

    def _apply_nerd_font_json_config(
        self,
        config: ResolvedConfig,
        data: dict[str, Any],
    ) -> None:
        if "nerd_font" in data:
            nerd_font = dict(data["nerd_font"])
            if "enable" in nerd_font:
                config.nerd_font.enable = require_bool(
                    nerd_font["enable"], "nerd_font.enable"
                )
            if "version" in nerd_font:
                config.nerd_font.version = str(nerd_font["version"])
            if "mono" in nerd_font:
                config.nerd_font.mono = require_bool(
                    nerd_font["mono"], "nerd_font.mono"
                )
            if "propo" in nerd_font:
                config.nerd_font.propo = require_bool(
                    nerd_font["propo"], "nerd_font.propo"
                )
            if "variable" in nerd_font:
                config.nerd_font.variable = require_bool(
                    nerd_font["variable"], "nerd_font.variable"
                )
            if "use_font_patcher" in nerd_font:
                config.nerd_font.use_font_patcher = require_bool(
                    nerd_font["use_font_patcher"], "nerd_font.use_font_patcher"
                )
            if "glyphs" in nerd_font:
                config.nerd_font.glyphs = require_string_list(
                    nerd_font["glyphs"], "nerd_font.glyphs"
                )
            if "extra_args" in nerd_font:
                config.nerd_font.extra_args = require_string_list(
                    nerd_font["extra_args"], "nerd_font.extra_args"
                )

    def _resolve_cjk_selection(
        self,
        raw_cjk: dict[str, Any] | None,
        legacy_cn: dict[str, Any] | None,
        *,
        max_cjk_width: int,
    ) -> CJKBuildSelection:
        return resolve_cjk_selection(
            raw_cjk,
            legacy_cn,
            self.project_root,
            max_cjk_width=max_cjk_width,
        )

    def _resolve_cjk_locales(
        self,
        raw_cjk: dict[str, Any] | None,
    ) -> CJKLocaleSelection:
        return resolve_cjk_locales(raw_cjk, self.project_root)

    def _resolve_cjk_common_options(
        self,
        raw_cjk: dict[str, Any] | None,
    ) -> CJKCommonBuildOptions:
        return resolve_cjk_common_options(raw_cjk)

    def _build_cjk_entries(
        self,
        locale_selection: CJKLocaleSelection,
        common_options: CJKCommonBuildOptions,
        *,
        max_cjk_width: int,
    ) -> list[ResolvedCJKBuildEntry]:
        return build_cjk_entries(
            locale_selection,
            common_options,
            max_cjk_width=max_cjk_width,
        )

    def _apply_cli_overrides(self, config: ResolvedConfig, args) -> None:
        apply_behavior_cli(config, args)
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
            self._validate_googlefonts_cli_conflicts(args)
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
        else:
            config.cjk.entries = self._build_cjk_entries(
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
        if config.behavior.qa and not config.wants_format("variable"):
            raise ValueError("--qa requires variable format output")

    @staticmethod
    def _validate_googlefonts_cli_conflicts(args) -> None:
        formats = getattr(args, "formats", None)
        if formats is not None and set(formats) != {"variable", "ttf", "otf"}:
            raise ValueError(
                "--googlefonts cannot be combined with conflicting --format"
            )
        if getattr(args, "ttf_only", False):
            raise ValueError("--googlefonts cannot be combined with --ttf-only")
        if getattr(args, "hinted", None) is True:
            raise ValueError("--googlefonts cannot be combined with --hinted")
        if getattr(args, "nerd_font", None) is True or any(
            bool(getattr(args, attr, False))
            for attr in ("nf_mono", "nf_propo", "nf_variable", "font_patcher")
        ):
            raise ValueError(
                "--googlefonts cannot be combined with Nerd Font CLI options"
            )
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

    def _apply_identity(self, config: ResolvedConfig) -> None:
        version_tag = self.version_tag
        base_name = config.identity.base_family_name
        name_parts = [word.capitalize() for word in base_name.split(" ")]
        if config.feature.normal:
            name_parts.append("Normal")
        if not config.feature.liga:
            name_parts.append("NL")

        width_name = config.get_width_name()
        if width_name:
            name_parts.append(width_name)
        if config.debug:
            name_parts.append("Debug")

        version_core = version_tag.removeprefix("v").split("-", 1)[0]
        major, minor = version_core.split(".")
        if config.identity.font_version is None:
            config.identity.font_version = font_version_for_core(version_core)

        beta = None
        if "-" in version_tag:
            beta = version_tag.split("-", 1)[1]

        config.identity.family_name = " ".join(name_parts)
        config.identity.family_name_compact = "".join(name_parts)
        config.identity.version_tag = version_tag
        config.identity.version = f"{major}.{minor}"
        config.identity.version_str = f"Version {config.identity.font_version}"
        config.identity.beta = beta


def resolve_default_build_config() -> ResolvedConfig:
    """Resolve the project build configuration for standalone CJK builds."""
    from scripts.utils.version import version_tag

    return BuildConfigResolver(version_tag=version_tag()).resolve_project_config()


__all__ = [
    "BuildConfigResolver",
    "ResolvedConfig",
    "resolve_default_build_config",
]
