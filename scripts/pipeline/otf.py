"""``fonts/OTF``: static OpenType (CFF) fonts."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from scripts.pipeline.outputs import base_inputs, base_key, static_files, target_styles
from scripts.pipeline.ttf import postprocess

if TYPE_CHECKING:
    from pathlib import Path

    from scripts.config.base import ResolvedConfig

name = "otf"
extension = ".otf"


def dirname(cfg: ResolvedConfig) -> str:
    return "OTF"


def deps(cfg: ResolvedConfig) -> tuple[str, ...]:
    return ()


def files(cfg: ResolvedConfig, directory: Path) -> list[Path]:
    return static_files(directory, cfg.family_name_compact, cfg, extension)


def key(cfg: ResolvedConfig) -> dict[str, Any]:
    return {"base": base_key(cfg), "styles": target_styles(cfg)}


def inputs(cfg: ResolvedConfig) -> list[Path]:
    return base_inputs()


def jobs(cfg: ResolvedConfig, directory: Path, raw: list[Path]) -> list[partial[Path]]:
    return [partial(postprocess, path, directory, cfg) for path in raw]
