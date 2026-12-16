from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from scripts.config.base import (
        BuildFormatId,
        ResolvedCJKBuildEntry,
        ResolvedConfig,
    )

BaseCompileFormat = Literal["variable", "ttf", "otf"]


@dataclass(frozen=True)
class BuildPlan:
    """Content stages and output policy derived from resolved configuration."""

    target_styles: list[str] | None
    required_base_formats: tuple[BaseCompileFormat, ...]
    build_woff2: bool
    build_nerd_font: bool
    build_nerd_font_variable: bool
    cjk_mode: Literal["variable", "static"] | None
    cleanup_base_static: bool
    archive: bool
    requested_formats: tuple[BuildFormatId, ...] = ()
    build_autohint: bool = False
    expose_variable: bool = False
    expose_ttf: bool = False
    expose_ttf_autohint: bool = False
    expose_otf: bool = False

    @classmethod
    def from_config(cls, config: ResolvedConfig) -> BuildPlan:
        if config.least_styles:
            target_styles = ["Regular", "Bold", "Italic", "BoldItalic"]
        elif config.debug:
            target_styles = ["Regular", "Italic"]
        else:
            target_styles = None

        cjk_entries = config.get_selected_cjk_entries()
        cjk_mode: Literal["variable", "static"] | None = (
            config.cjk_output_format if cjk_entries else None
        )

        expose_variable = config.wants_format("variable")
        expose_ttf = config.wants_format("ttf")
        expose_ttf_autohint = config.wants_format("ttf-autohint")
        expose_otf = config.wants_format("otf") and not config.debug
        build_woff2 = config.wants_format("woff2") and not config.debug
        build_nerd_font = config.nerd_font.enable and not config.nerd_font.variable
        build_nerd_font_variable = config.nerd_font.enable and config.nerd_font.variable
        build_autohint = config.needs_hinted_ttf()

        base_formats: list[BaseCompileFormat] = []
        if expose_variable or build_nerd_font_variable or cjk_mode == "variable":
            base_formats.append("variable")
        if (
            expose_ttf
            or expose_ttf_autohint
            or build_autohint
            or build_woff2
            or config.needs_nerd_font_static_base()
            or cjk_mode == "static"
        ):
            base_formats.append("ttf")
        if expose_otf:
            base_formats.append("otf")

        return cls(
            target_styles=target_styles,
            required_base_formats=tuple(base_formats),
            build_woff2=build_woff2,
            build_nerd_font=build_nerd_font,
            build_nerd_font_variable=build_nerd_font_variable,
            cjk_mode=cjk_mode,
            cleanup_base_static=not expose_ttf,
            archive=config.archive,
            requested_formats=tuple(config.formats),
            build_autohint=build_autohint,
            expose_variable=expose_variable,
            expose_ttf=expose_ttf,
            expose_ttf_autohint=expose_ttf_autohint,
            expose_otf=expose_otf,
        )

    def cjk_stage_targets(
        self,
        config: ResolvedConfig,
    ) -> list[tuple[str, ResolvedCJKBuildEntry, str]]:
        if not self.cjk_mode:
            return []

        targets: list[tuple[str, ResolvedCJKBuildEntry, str]] = []
        nf_available = (
            config.nerd_font.enable
            if self.cjk_mode == "variable"
            else self.build_nerd_font
        )
        for entry in config.get_selected_cjk_entries():
            include_nf = nf_available and entry.common_options.with_nerd_font
            output_locales: list[str] = []
            if include_nf:
                output_locales.append(
                    config.get_nf_variant().cjk_directory_name(entry.locale_name)
                )
            if not include_nf or config.use_cjk_both:
                output_locales.append(entry.locale_name)
            for output_locale in output_locales:
                stage = f"{output_locale.lower()}-{self.cjk_mode}"
                targets.append((stage, entry, output_locale))
        return targets

    def dependencies(
        self,
        config: ResolvedConfig,
        stage: str,
        targets: list[tuple[str, ResolvedCJKBuildEntry, str]] | None = None,
    ) -> tuple[str, ...]:
        static = "ttf-autohint" if config.use_hinted else "ttf"
        if stage in {"ttf-autohint", "woff2"}:
            return ("ttf",)
        if stage == "nf":
            return (static,)
        if stage == "nf-variable":
            return (
                ("variable", static)
                if config.nerd_font.uses_font_patcher()
                else ("variable",)
            )
        for name, _, locale in (
            targets if targets is not None else self.cjk_stage_targets(config)
        ):
            if name == stage:
                nf = locale.startswith(f"{config.get_nf_variant().directory_name}-")
                if self.cjk_mode == "static":
                    return ("nf" if nf else static,)
                if nf and config.nerd_font.uses_font_patcher():
                    return (
                        "variable",
                        static if self.build_nerd_font_variable else "nf",
                    )
                return ("variable",)
        return ()

    def requested_stages(self, config: ResolvedConfig) -> list[str]:
        stages: list[str] = []
        if self.expose_variable:
            stages.append("variable")
        if self.expose_ttf:
            stages.append("ttf")
        if self.expose_ttf_autohint:
            stages.append("ttf-autohint")
        if self.expose_otf:
            stages.append("otf")
        if self.build_woff2:
            stages.append("woff2")
        if self.build_nerd_font:
            stages.append("nf")
        if self.build_nerd_font_variable:
            stages.append("nf-variable")
        stages.extend(
            stage for stage, _entry, _locale in self.cjk_stage_targets(config)
        )
        return stages


__all__ = ["BaseCompileFormat", "BuildPlan"]
