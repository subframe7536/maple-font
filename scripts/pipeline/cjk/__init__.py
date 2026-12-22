"""CJK outputs: Maple (or Maple Nerd Font) merged with a CJK base font."""

from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.pipeline.cjk.output import CJKOutput
from scripts.pipeline.cjk.static import CJKStatic
from scripts.pipeline.cjk.variable import CJKVariable

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig


def cjk_outputs(cfg: ResolvedConfig) -> list[CJKOutput]:
    """Every CJK output the config asks for; Nerd Font profiles come first."""
    kind = CJKVariable if cfg.cjk_output_format == "variable" else CJKStatic
    nf_available = cfg.nerd_font.enable and (
        kind is CJKVariable or not cfg.nerd_font.variable
    )
    outputs: list[CJKOutput] = []
    for entry in cfg.get_selected_cjk_entries():
        nf = nf_available and entry.common_options.with_nerd_font
        if nf:
            label = cfg.get_nf_variant().cjk_directory_name(entry.locale_name)
            outputs.append(kind(cfg, entry, label, nf=True))
        if not nf or cfg.use_cjk_both:
            outputs.append(kind(cfg, entry, entry.locale_name, nf=False))
    return outputs


__all__ = ["CJKOutput", "CJKStatic", "CJKVariable", "cjk_outputs"]
