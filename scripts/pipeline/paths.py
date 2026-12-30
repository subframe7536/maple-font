"""Shared build paths, style lists, source lookups, and directory helpers."""

from __future__ import annotations

import plistlib
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.designspace import read_default_source_vertical_metric
from scripts.utils.files import TEMP_DIR

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig

SRC = Path("sources")
OUT = Path("fonts")
CACHE = OUT / ".cache"
TEMP = TEMP_DIR
# Upstream outputs nobody asked for are built here and removed afterwards.
INTERNAL = TEMP / "internal"

DEFAULT_STYLES: tuple[str, ...] = (
    "Thin",
    "ThinItalic",
    "ExtraLight",
    "ExtraLightItalic",
    "Light",
    "LightItalic",
    "Regular",
    "Italic",
    "Medium",
    "MediumItalic",
    "SemiBold",
    "SemiBoldItalic",
    "Bold",
    "BoldItalic",
    "ExtraBold",
    "ExtraBoldItalic",
)


def target_styles(cfg: ResolvedConfig) -> list[str] | None:
    """Styles to build, or None for all of them."""
    if cfg.least_styles:
        return ["Regular", "Bold", "Italic", "BoldItalic"]
    if cfg.debug:
        return ["Regular", "Italic"]
    return None


def styles(cfg: ResolvedConfig) -> tuple[str, ...]:
    chosen = target_styles(cfg)
    return tuple(chosen) if chosen is not None else DEFAULT_STYLES


def static_base_name(cfg: ResolvedConfig) -> str:
    """The static TTF that Nerd Font and CJK are built on."""
    return "ttf-autohint" if cfg.use_hinted else "ttf"


def static_paths(
    directory: Path, prefix: str, cfg: ResolvedConfig, extension: str = ".ttf"
) -> list[Path]:
    return [directory / f"{prefix}-{style}{extension}" for style in styles(cfg)]


def variable_paths(directory: Path, prefix: str) -> list[Path]:
    return [directory / f"{prefix}[wght].ttf", directory / f"{prefix}-Italic[wght].ttf"]


def feature_path(is_italic: bool, is_cjk: bool = False) -> Path:
    name = ("italic" if is_italic else "regular") + ("_cn" if is_cjk else "")
    return SRC / "features" / f"{name}.fea"


def read_glyph_aliases(is_italic: bool) -> dict[str, str]:
    style = "Italic" if is_italic else "Regular"
    lib = SRC / f"MapleMono-{style}.ufo" / "lib.plist"
    if not lib.is_file():
        return {}
    with lib.open("rb") as stream:
        return plistlib.load(stream).get("public.postscriptNames", {})


@cache
def read_vertical_metric(italic: bool = False) -> tuple[int, int]:
    """Ascender and descender of the committed sources, before any line-height scaling."""
    path = SRC / ("MapleMono-Italic.designspace" if italic else "MapleMono.designspace")
    metric = read_default_source_vertical_metric(path)
    if metric is None:
        raise FileNotFoundError(f"{path} has no default source")
    return metric


def prune_files(directory: Path, keep: list[Path], pattern: str = "*") -> None:
    """Remove files left over from an earlier build of this directory."""
    if not directory.is_dir():
        return
    wanted = {path.resolve() for path in keep}
    for candidate in directory.glob(pattern):
        if candidate.is_file() and candidate.resolve() not in wanted:
            candidate.unlink()


def require_files(paths: list[Path], what: str) -> None:
    """Fail early when an input or a freshly built output is missing or empty."""
    missing = [path for path in paths if not path.is_file() or path.stat().st_size == 0]
    if missing:
        raise FileNotFoundError(
            f"Missing {what} files: {', '.join(str(path) for path in missing)}"
        )


def require_unique(paths: list[Path], what: str) -> None:
    """Reject output collisions before parallel jobs can overwrite each other."""
    duplicates = sorted({str(path) for path in paths if paths.count(path) > 1})
    if duplicates:
        raise ValueError(f"Duplicate {what} output paths: {', '.join(duplicates)}")
