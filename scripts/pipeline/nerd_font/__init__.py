from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig


def requires_font_patcher(cfg: ResolvedConfig) -> bool:
    """Return whether a resolved build will run Nerd Font patching with FontForge."""
    return cfg.nerd_font.enable and cfg.nerd_font.uses_font_patcher()


def needs_font_patcher_for_args(
    args: list[str] | None = None,
    *,
    project_root: str | Path = ".",
) -> bool:
    """Resolve build CLI arguments and report whether FontForge/FontPatcher is needed."""
    from scripts.config.cli import parse_args
    from scripts.config.resolver import BuildConfigResolver
    from scripts.utils.version import version_tag

    resolved_version = version_tag()
    parsed = parse_args(args, version=resolved_version)
    config = BuildConfigResolver(
        project_root=project_root,
        version_tag=resolved_version,
    ).resolve(parsed)
    return requires_font_patcher(config)
