from __future__ import annotations

from dataclasses import asdict, dataclass, field
from os import getenv
from typing import TYPE_CHECKING, Any, Literal

from scripts.cjk.config.parser import serialize_cjk_build_config
from scripts.config.normalize import (
    BUILTIN_CJK_LOCALES,
    DEFAULT_BUILD_FORMATS,
    WIDTH_MAP,
    BuildFormatId,
    BuiltinCJKLocaleId,
    CJKOutputFormat,
    default_feature_freeze,
    default_weight_mapping,
    format_freeze_config,
    normalize_feature_freeze,
    serialize_codepoint_alias,
)
from scripts.feature.catalog import LIGATURE_FEATURES, TAG_LIGATURE_FEATURES
from scripts.font_ops.nerd_font import NerdFontVariant

if TYPE_CHECKING:
    from scripts.cjk.config.models import CJKBuildConfig
    from scripts.cjk.presets import CJKPresetSpec


@dataclass(slots=True)
class BuildBehaviorConfig:
    archive: bool = False
    debug: bool = False
    cache: bool = True
    least_styles: bool = False
    apply_fea_file: bool = False
    googlefonts: bool = False
    qa: bool = False
    cjk_output_format: CJKOutputFormat = "static"
    formats: list[BuildFormatId] = field(
        default_factory=lambda: list(DEFAULT_BUILD_FORMATS)
    )
    use_cjk_both: bool = False


@dataclass(frozen=True, slots=True)
class CustomTagConfig:
    source: str
    target: str

    def to_dict(self) -> dict[str, str]:
        return {"source": self.source, "target": self.target}


@dataclass(slots=True)
class FeatureBuildConfig:
    normal: bool = False
    standard_zero: bool = False
    legacy_thin_weight_class: bool = False
    feat: list[str] = field(default_factory=list)
    disable_feat: list[str] = field(default_factory=list)
    # Features enabled only by `--normal`, not by `--feat` or config.json.
    normal_implied: list[str] = field(default_factory=list)
    hinted: bool = True
    liga: bool = True
    infinite_arrow: bool = True
    remove_tag_liga: bool = False
    custom_tag: list[CustomTagConfig] = field(default_factory=list)
    line_height: float = 1.0
    width: str = "default"


@dataclass(slots=True)
class NerdFontBuildConfig:
    enable: bool = False
    version: str = "3.5.0"
    mono: bool = False
    propo: bool = False
    variable: bool = False
    use_font_patcher: bool = False
    glyphs: list[str] = field(default_factory=lambda: ["--complete"])
    extra_args: list[str] = field(default_factory=list)
    font_forge_bin: str | None = None

    def uses_font_patcher(self) -> bool:
        return bool(
            self.extra_args or self.use_font_patcher or self.glyphs != ["--complete"]
        )

    def to_dict(self, *, include_enable: bool = True) -> dict[str, Any]:
        data = asdict(self)
        if not include_enable:
            data.pop("enable", None)
        if self.font_forge_bin is None:
            data.pop("font_forge_bin", None)
        return data


@dataclass(slots=True)
class CJKCommonBuildOptions:
    with_nerd_font: bool = True
    fix_meta_table: bool = True
    # CLI-only override (--cjk-lang); not read from project config.json.
    language: str | None = None
    clean_cache: bool = False
    narrow: bool = False
    use_hinted: bool = False
    scale_factor: tuple[float, float] = (1.0, 1.0)
    scale_punctuation_factor: tuple[float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.language is None:
            data.pop("language", None)
        data["scale_factor"] = list(self.scale_factor)
        data["scale_punctuation_factor"] = (
            list(self.scale_punctuation_factor)
            if self.scale_punctuation_factor is not None
            else None
        )
        return data


@dataclass(slots=True)
class CustomCJKEntryConfig:
    enable: bool
    build_config: CJKBuildConfig

    def to_dict(self) -> dict[str, Any]:
        data = serialize_cjk_build_config(self.build_config)
        data["enable"] = self.enable
        return data


@dataclass(slots=True)
class CJKLocaleSelection:
    cn: bool = False
    jp: bool = False
    tc: bool = False
    kr: bool = False
    custom: list[CustomCJKEntryConfig] = field(default_factory=list)

    def builtin_enabled_locales(self) -> list[BuiltinCJKLocaleId]:
        return [locale for locale in BUILTIN_CJK_LOCALES if bool(getattr(self, locale))]

    def set_builtin_enabled(self, locale: BuiltinCJKLocaleId, enabled: bool) -> None:
        setattr(self, locale, enabled)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cn": self.cn,
            "jp": self.jp,
            "tc": self.tc,
            "kr": self.kr,
            "custom": [entry.to_dict() for entry in self.custom],
        }


@dataclass(slots=True)
class ResolvedCJKBuildEntry:
    entry_id: str
    locale_name: str
    build_config: CJKBuildConfig
    common_options: CJKCommonBuildOptions
    is_builtin: bool
    preset_id: BuiltinCJKLocaleId | None = None
    preset_spec: CJKPresetSpec | None = None

    @property
    def display_name(self) -> str:
        return self.locale_name

    @property
    def download_locale(self) -> BuiltinCJKLocaleId | None:
        return self.preset_id if self.is_builtin else None


@dataclass(slots=True)
class CJKBuildSelection:
    locales: CJKLocaleSelection = field(default_factory=CJKLocaleSelection)
    common_options: CJKCommonBuildOptions = field(default_factory=CJKCommonBuildOptions)
    entries: list[ResolvedCJKBuildEntry] = field(default_factory=list)

    def selected_entries(self) -> list[ResolvedCJKBuildEntry]:
        return list(self.entries)

    def to_dict(self) -> dict[str, Any]:
        return {
            "locales": self.locales.to_dict(),
            **self.common_options.to_dict(),
        }


@dataclass(slots=True)
class BuildIdentityConfig:
    base_family_name: str = "Maple Mono"
    family_name: str = "Maple Mono"
    family_name_compact: str = "MapleMono"
    version_tag: str = ""
    version: str = ""
    version_str: str = ""
    font_version: str | None = None
    beta: str | None = None


@dataclass(slots=True)
class BuildMetricsConfig:
    weight_mapping: dict[str, int] = field(default_factory=default_weight_mapping)
    codepoint_alias: dict[int, int] = field(default_factory=dict)
    vertical_metric: tuple[int, int] = (1020, -300)
    glyph_width: int = 600
    glyph_width_cn_narrow: int = 1000
    ttfautohint_param: dict[str, Any] = field(default_factory=dict)
    pool_size: int = 1 if getenv("CODESPACE_NAME") else 4
    github_mirror: str = "github.com"


@dataclass(slots=True)
class ResolvedConfig:
    behavior: BuildBehaviorConfig = field(default_factory=BuildBehaviorConfig)
    feature: FeatureBuildConfig = field(default_factory=FeatureBuildConfig)
    nerd_font: NerdFontBuildConfig = field(default_factory=NerdFontBuildConfig)
    cjk: CJKBuildSelection = field(default_factory=CJKBuildSelection)
    identity: BuildIdentityConfig = field(default_factory=BuildIdentityConfig)
    metrics: BuildMetricsConfig = field(default_factory=BuildMetricsConfig)
    feature_freeze: dict[str, str] = field(default_factory=default_feature_freeze)

    @property
    def archive(self) -> bool:
        return self.behavior.archive

    @property
    def debug(self) -> bool:
        return self.behavior.debug

    @property
    def cache(self) -> bool:
        return self.behavior.cache

    @property
    def least_styles(self) -> bool:
        return self.behavior.least_styles

    @property
    def apply_fea_file(self) -> bool:
        return self.behavior.apply_fea_file

    @property
    def cjk_output_format(self) -> CJKOutputFormat:
        return self.behavior.cjk_output_format

    @property
    def formats(self) -> list[BuildFormatId]:
        return self.behavior.formats

    @property
    def use_cjk_both(self) -> bool:
        return self.behavior.use_cjk_both

    @property
    def googlefonts(self) -> bool:
        return self.behavior.googlefonts

    @property
    def qa(self) -> bool:
        return self.behavior.qa

    @property
    def family_name(self) -> str:
        return self.identity.family_name

    @property
    def family_name_compact(self) -> str:
        return self.identity.family_name_compact

    @property
    def version(self) -> str:
        return self.identity.version

    @property
    def version_str(self) -> str:
        return self.identity.version_str

    @property
    def font_version(self) -> str:
        if self.identity.font_version is None:
            raise ValueError("Font version has not been resolved")
        return self.identity.font_version

    @property
    def version_tag(self) -> str:
        return self.identity.version_tag

    @property
    def beta(self) -> str | None:
        return self.identity.beta

    @property
    def use_hinted(self) -> bool:
        return self.feature.hinted

    @property
    def legacy_thin_weight_class(self) -> bool:
        return self.feature.legacy_thin_weight_class

    @property
    def enable_ligature(self) -> bool:
        return self.feature.liga

    @property
    def infinite_arrow(self) -> bool:
        return self.feature.infinite_arrow

    @property
    def remove_tag_liga(self) -> bool:
        return self.feature.remove_tag_liga

    @property
    def custom_tag(self) -> list[CustomTagConfig]:
        return self.feature.custom_tag

    @property
    def line_height(self) -> float:
        return self.feature.line_height

    @property
    def width(self) -> str:
        return self.feature.width

    @property
    def pool_size(self) -> int:
        return self.metrics.pool_size

    @property
    def weight_mapping(self) -> dict[str, int]:
        return self.metrics.weight_mapping

    @property
    def codepoint_alias(self) -> dict[int, int]:
        return self.metrics.codepoint_alias

    @property
    def vertical_metric(self) -> tuple[int, int]:
        return self.metrics.vertical_metric

    @property
    def glyph_width(self) -> int:
        return self.metrics.glyph_width

    @property
    def glyph_width_cn_narrow(self) -> int:
        return self.metrics.glyph_width_cn_narrow

    @property
    def ttfautohint_param(self) -> dict[str, Any]:
        return self.metrics.ttfautohint_param

    @property
    def github_mirror(self) -> str:
        return self.metrics.github_mirror

    def effective_feature_freeze(self) -> dict[str, str]:
        """Return the normalized freeze states after ligature removal.

        ``--no-liga`` removes every ligature feature and ``--remove-tag-liga``
        the tag ones, except with ``--apply-fea-file``, which uses the file as
        it is. A feature the user froze on (``--feat`` or ``feature_freeze``)
        is kept, so an explicit choice wins over the removal. Sets that only
        ``--normal`` enables count as removable. GSUB generation, font names
        and build logs all read this one result.

        Features that only select glyphs made by ``calt`` need no handling:
        they become no-ops once ``calt`` is empty. Editors that turn ``calt``
        off in the default font still get the ligatures when the user turns a
        set on; that runtime behavior is unchanged.
        """
        freeze = normalize_feature_freeze(self.feature_freeze, self.enable_ligature)
        removed: tuple[str, ...] = ()
        if not self.enable_ligature:
            removed = LIGATURE_FEATURES
        elif self.remove_tag_liga and not self.apply_fea_file:
            removed = TAG_LIGATURE_FEATURES
        for tag in removed:
            if freeze.get(tag) != "1" or tag in self.feature.normal_implied:
                freeze[tag] = "-1"
        return freeze

    @property
    def freeze_config_str(self) -> str:
        suffix = format_freeze_config(self.effective_feature_freeze())
        # Disabling ss03 alone keeps the default tag lookups in calt.
        if self.enable_ligature and self.remove_tag_liga and not self.apply_fea_file:
            suffix += "NoTagLiga;"
        return suffix

    def get_target_width(self) -> int:
        return WIDTH_MAP.get(self.width, WIDTH_MAP["default"])

    def get_width_name(self) -> Literal["NR", "SL"] | None:
        if self.width == "narrow":
            return "NR"
        if self.width == "slim":
            return "SL"
        return None

    def get_selected_cjk_entries(self) -> list[ResolvedCJKBuildEntry]:
        return self.cjk.selected_entries()

    def wants_format(self, build_format: str) -> bool:
        return build_format in self.formats

    def uses_font_patcher(self) -> bool:
        """Return whether Nerd Font builds must run FontPatcher instead of prebuilt bases."""
        return self.nerd_font.uses_font_patcher() or self.get_width_name() is not None

    def needs_hinted_ttf(self) -> bool:
        """Return whether this build exposes or consumes hinted base TTFs."""
        if self.wants_format("ttf-autohint"):
            return True
        if not self.use_hinted:
            return False
        if self.nerd_font.enable and (
            not self.nerd_font.variable or self.uses_font_patcher()
        ):
            return True
        if self.cjk_output_format != "static":
            return False
        return any(
            self.use_cjk_both
            or not (self.nerd_font.enable and entry.common_options.with_nerd_font)
            for entry in self.get_selected_cjk_entries()
        )

    def needs_nerd_font_static_base(self) -> bool:
        """Return whether NF processing needs a static Maple base font."""
        return self.nerd_font.enable and (
            not self.nerd_font.variable or self.uses_font_patcher()
        )

    def get_nf_suffix(self) -> Literal["Mono", "Propo", ""]:
        return self.get_nf_variant().suffix

    def get_nf_variant(self) -> NerdFontVariant:
        return NerdFontVariant.from_options(
            mono=self.nerd_font.mono,
            propo=self.nerd_font.propo,
            extra_args=self.nerd_font.extra_args,
        )

    def get_cell_width(self) -> int:
        return self.get_target_width() if self.get_width_name() else self.glyph_width

    def get_valid_glyph_width_list(
        self,
        is_cjk: bool = False,
        cjk_narrow: bool = False,
    ) -> list[int]:
        cell_width = self.get_cell_width()
        result = [0, cell_width]
        if is_cjk:
            cjk_width = self.glyph_width_cn_narrow if cjk_narrow else 2 * cell_width
            if cjk_width not in result:
                result.append(cjk_width)
        return result

    def to_dict(self) -> dict[str, Any]:
        if self.googlefonts:
            return {
                **self.to_build_record(),
                "archive": self.archive,
                "cache": self.cache,
                "qa": self.qa,
            }
        return {
            "behavior": asdict(self.behavior),
            "feature": {
                **asdict(self.feature),
                "feature_freeze": dict(self.feature_freeze),
                "freeze_config_str": self.freeze_config_str,
            },
            "nerd_font": self.nerd_font.to_dict(),
            "cjk": self.cjk.to_dict(),
            "identity": asdict(self.identity),
            "metrics": {
                **asdict(self.metrics),
                "vertical_metric": list(self.metrics.vertical_metric),
                "codepoint_alias": serialize_codepoint_alias(
                    self.metrics.codepoint_alias
                ),
            },
        }

    def to_build_record(self) -> dict[str, Any]:
        if self.googlefonts:
            return {
                "googlefonts": True,
                "recipe": "sources/config.yaml",
                "formats": list(self.formats),
            }
        return {
            "version": self.version_tag,
            "font_version": self.font_version,
            "family_name": self.family_name,
            "line_height": self.line_height,
            "width": self.width,
            "use_hinted": self.use_hinted,
            "ligature": self.enable_ligature,
            "remove_tag_liga": self.remove_tag_liga,
            "custom_tag": [entry.to_dict() for entry in self.custom_tag],
            "infinite_arrow": self.infinite_arrow,
            "standard_zero": self.feature.standard_zero,
            "weight_mapping": dict(self.weight_mapping),
            "codepoint_alias": serialize_codepoint_alias(self.codepoint_alias),
            "feature_freeze": dict(self.feature_freeze),
            "formats": list(self.formats),
            "nerd_font": self.nerd_font.to_dict(include_enable=False),
            "cjk_format": self.cjk_output_format,
            "cjk": self.cjk.to_dict(),
        }


__all__ = [
    "BuildBehaviorConfig",
    "BuildIdentityConfig",
    "BuildMetricsConfig",
    "CJKBuildSelection",
    "CJKCommonBuildOptions",
    "CJKLocaleSelection",
    "CustomCJKEntryConfig",
    "CustomTagConfig",
    "FeatureBuildConfig",
    "NerdFontBuildConfig",
    "ResolvedCJKBuildEntry",
    "ResolvedConfig",
]
