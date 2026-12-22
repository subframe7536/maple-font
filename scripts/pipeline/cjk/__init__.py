"""CJK outputs: Maple (or Maple Nerd Font) merged with a CJK base font.

Each selected locale produces up to two outputs: a Nerd Font one (``nf=True``) and
a plain one. The output name is ``<locale>-<mode>``, for example ``nf-cn-static``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from scripts.cjk.config import serialize_cjk_build_config
from scripts.pipeline.outputs import (
    SRC,
    static_base,
    static_files,
    target_styles,
    variable_files,
)
from scripts.utils.logging import TaskName, log_task, log_task_complete

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.pipeline.outputs import Layout


@dataclass(frozen=True)
class CJKOutput:
    entry: ResolvedCJKBuildEntry
    locale: str  # directory label, e.g. "CN" or "NF-CN"
    nf: bool
    mode: Literal["static", "variable"]

    @property
    def name(self) -> str:
        return f"{self.locale.lower()}-{self.mode}"

    def dirname(self, cfg: ResolvedConfig) -> str:
        return self.locale if self.mode == "static" else f"Variable-{self.locale}"

    def deps(self, cfg: ResolvedConfig) -> tuple[str, ...]:
        if self.mode == "static":
            return ("nf",) if self.nf else (static_base(cfg),)
        if self.nf and cfg.nerd_font.variable:
            return ("nf-variable",)
        if self.nf and cfg.nerd_font.uses_font_patcher():
            return ("variable", "nf")
        return ("variable",)

    def files(self, cfg: ResolvedConfig, directory: Path) -> list[Path]:
        prefix = f"{cfg.family_name_compact}-"
        if self.nf:
            prefix += f"{cfg.get_nf_variant().symbol}-"
        prefix += self.entry.locale_name
        if self.mode == "variable":
            return variable_files(directory, prefix)
        return static_files(directory, prefix, cfg)

    def key(self, cfg: ResolvedConfig) -> dict[str, Any]:
        config = self.entry.build_config
        options = self.entry.common_options
        static = self.mode == "static"
        return {
            "entry": serialize_cjk_build_config(config),
            "naming": asdict(config.naming),
            "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
            "common_options": {
                name: value
                for name, value in options.to_dict().items()
                if name != "clean_cache"
            },
            "locale": self.locale,
            "mode": self.mode,
            "narrow_width": cfg.glyph_width_cn_narrow if options.narrow else None,
            "styles": target_styles(cfg) if static else None,
            "ttfautohint_param": cfg.ttfautohint_param
            if static and options.use_hinted
            else None,
            "nerd_font": cfg.nerd_font.to_dict(include_enable=False)
            if self.nf
            else None,
            "apply_fea_file": cfg.apply_fea_file,
            "version": cfg.version_str,
            "beta": cfg.beta,
        }

    def inputs(self, cfg: ResolvedConfig) -> list[Path]:
        config = self.entry.build_config
        return [config.output.dir, config.feature_font_path, SRC / "features"]


def outputs(cfg: ResolvedConfig) -> list[CJKOutput]:
    """Every CJK output the config asks for; Nerd Font profiles come first."""
    mode = cfg.cjk_output_format
    nf_available = cfg.nerd_font.enable and (
        mode == "variable" or not cfg.nerd_font.variable
    )
    result: list[CJKOutput] = []
    for entry in cfg.get_selected_cjk_entries():
        nf = nf_available and entry.common_options.with_nerd_font
        if nf:
            label = cfg.get_nf_variant().cjk_directory_name(entry.locale_name)
            result.append(CJKOutput(entry, label, True, mode))
        if not nf or cfg.use_cjk_both:
            result.append(CJKOutput(entry, entry.locale_name, False, mode))
    return result


def build(
    cfg: ResolvedConfig, layout: Layout, executor: Executor, todo: list[CJKOutput]
) -> None:
    """Build the given outputs, sharing one CJK base per locale."""
    from scripts.pipeline.cjk import static, variable

    by_locale: dict[str, list[CJKOutput]] = {}
    for output in todo:
        by_locale.setdefault(output.entry.locale_name, []).append(output)

    for outs in by_locale.values():
        entry = outs[0].entry
        mode = outs[0].mode
        started_at = log_task(
            TaskName.CJK,
            "Build CJK %s outputs (%s)",
            mode,
            ", ".join(out.locale for out in outs),
            task_label=entry.locale_name.lower(),
            force_separator=True,
        )
        scoped = replace(cfg, cjk=replace(cfg.cjk, entries=[entry]))
        count = (
            static.build(scoped, layout, executor, outs)
            if mode == "static"
            else variable.build(scoped, layout, executor, outs)
        )
        log_task_complete(started_at, f"{count} fonts")
