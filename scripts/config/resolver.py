from __future__ import annotations

import json
from os import getenv
from pathlib import Path
from typing import Any

from scripts.config.base import (
    BuildBehaviorConfig,
    BuildIdentityConfig,
    BuildMetricsConfig,
    CJKBuildSelection,
    FeatureBuildConfig,
    NerdFontBuildConfig,
    ResolvedConfig,
)
from scripts.config.cjk import resolve_cjk_selection
from scripts.config.normalize import (
    WIDTH_MAP,
    default_feature_freeze,
    default_weight_mapping,
    normalize_build_formats,
    normalize_cjk_output_format,
    parse_codepoint_alias,
    require_bool,
    require_string_list,
)
from scripts.config.overrides import apply_cli_overrides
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
        apply_cli_overrides(config, args)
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
        config.cjk = resolve_cjk_selection(
            data.get("cjk"),
            data.get("cn"),
            self.project_root,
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
            config.metrics.pool_size = (
                1 if getenv("CODESPACE_NAME") else int(data["pool_size"])
            )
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
            if "font_forge_bin" in nerd_font:
                raw_bin = nerd_font["font_forge_bin"]
                config.nerd_font.font_forge_bin = (
                    str(raw_bin) if raw_bin is not None else None
                )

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
