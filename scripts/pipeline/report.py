"""The messages at the start and end of a build."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from scripts.pipeline.outputs import OUT, target_styles
from scripts.utils.logging import TaskName, log_task

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig


def announce_build(cfg: ResolvedConfig) -> float:
    """Log what is about to be built and return the start time."""
    cjk_entries = cfg.get_selected_cjk_entries()
    cjk_summary = "off"
    if cjk_entries:
        locales = ", ".join(entry.display_name for entry in cjk_entries)
        cjk_summary = f"{cfg.cjk_output_format} ({locales})"
    options = [
        label
        for enabled, label in (
            (cfg.use_hinted, "hinting"),
            (cfg.enable_ligature, "ligatures"),
        )
        if enabled
    ]
    styles = target_styles(cfg)
    details = [
        f"  Formats: {', '.join(item.upper() for item in cfg.formats)}",
        f"  Styles: {', '.join(styles) if styles else 'all'}",
        f"  Options: {', '.join(options) or 'none'}",
        f"  Nerd Font: {'on' if cfg.nerd_font.enable else 'off'}",
        f"  CJK: {cjk_summary}",
        f"  Cache: {'on' if cfg.cache else 'off'}",
    ]
    if cfg.archive:
        details.append("  Archive: on")
    if cfg.width != "default":
        details.append(
            f"  Width: {cfg.width} ({cfg.glyph_width} -> {cfg.get_target_width()}, "
            f"suffix {cfg.get_width_name()})"
        )
    if cfg.line_height != 1:
        details.append(f"  Line height: {cfg.line_height:g}")
    log_task(
        TaskName.BUILD,
        "%s %s\n%s",
        cfg.family_name,
        cfg.version_str.removeprefix("Version "),
        "\n".join(details),
    )
    return time.time()


def announce_finish(cfg: ResolvedConfig, started: float) -> None:
    cjk_entries = cfg.get_selected_cjk_entries()
    log_task(
        TaskName.BUILD,
        "Build completed, took %.2fs:\n"
        "  Directory: %s\n"
        "  Family: %s\n"
        "  Width: %s units\n"
        "  Feature configuration: %s\n"
        "  Nerd Font: %s\n"
        "  CJK: %s (%s)",
        time.time() - started,
        OUT.resolve(),
        cfg.family_name,
        cfg.get_target_width(),
        cfg.freeze_config_str or "default config",
        "built" if cfg.nerd_font.enable else "not built",
        ", ".join(entry.locale_name for entry in cjk_entries) or "none",
        "built" if cjk_entries else "not built",
    )
