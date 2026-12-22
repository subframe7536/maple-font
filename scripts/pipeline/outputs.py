"""Paths, style lists and the interface every output type implements.

An output type is one module (or package) under ``scripts/pipeline/``. It names
itself, says which outputs it reads, where its files go and what config changes
should rebuild it. ``build.py`` does the rest.
"""

from __future__ import annotations

import plistlib
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from scripts.config.normalize import normalize_feature_freeze
from scripts.font_ops.designspace import read_default_source_vertical_metric

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig

SRC = Path("sources")
OUT = Path("fonts")
TEMP = OUT / "temp"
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

# Output name -> directory that holds its files in this run.
Layout = dict[str, Path]


class Output(Protocol):
    """What ``build.py`` needs to know about one kind of output."""

    @property
    def name(self) -> str: ...

    def dirname(self, cfg: ResolvedConfig) -> str:
        """Directory name below ``fonts/``."""
        ...

    def deps(self, cfg: ResolvedConfig) -> tuple[str, ...]:
        """Names of the outputs this one is made from."""
        ...

    def files(self, cfg: ResolvedConfig, directory: Path) -> list[Path]:
        """Every file this output owns inside ``directory``."""
        ...

    def key(self, cfg: ResolvedConfig) -> dict[str, Any]:
        """Config that changes this output. Dependencies are added by the caller."""
        ...

    def inputs(self, cfg: ResolvedConfig) -> list[Path]:
        """Files and directories whose modification time can make this output stale."""
        ...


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


def static_base(cfg: ResolvedConfig) -> str:
    """The static TTF that Nerd Font and CJK are built on."""
    return "ttf-autohint" if cfg.use_hinted else "ttf"


def static_files(
    directory: Path, prefix: str, cfg: ResolvedConfig, extension: str = ".ttf"
) -> list[Path]:
    return [directory / f"{prefix}-{style}{extension}" for style in styles(cfg)]


def variable_files(directory: Path, prefix: str) -> list[Path]:
    return [directory / f"{prefix}[wght].ttf", directory / f"{prefix}-Italic[wght].ttf"]


def feature_file(is_italic: bool, is_cjk: bool = False) -> Path:
    name = ("italic" if is_italic else "regular") + ("_cn" if is_cjk else "")
    return SRC / "features" / f"{name}.fea"


def glyph_aliases(is_italic: bool) -> dict[str, str]:
    style = "Italic" if is_italic else "Regular"
    lib = SRC / f"MapleMono-{style}.ufo" / "lib.plist"
    if not lib.is_file():
        return {}
    with lib.open("rb") as stream:
        return plistlib.load(stream).get("public.postscriptNames", {})


@cache
def vertical_metric() -> tuple[int, int]:
    """Ascender and descender of the committed sources, before any line-height scaling."""
    metric = read_default_source_vertical_metric(SRC / "MapleMono.designspace")
    if metric is None:
        raise FileNotFoundError("sources/MapleMono.designspace has no default source")
    return metric


def base_key(cfg: ResolvedConfig) -> dict[str, Any]:
    """Config that shapes every Maple font (variable, TTF and OTF)."""
    record = cfg.to_build_record()
    return {
        **{
            name: record[name]
            for name in (
                "family_name",
                "font_version",
                "line_height",
                "width",
                "ligature",
                "remove_tag_liga",
                "infinite_arrow",
                "standard_zero",
                "weight_mapping",
                "codepoint_alias",
            )
        },
        "feature_freeze": normalize_feature_freeze(
            cfg.feature_freeze, cfg.enable_ligature
        ),
        "normal": cfg.feature.normal,
        "legacy_thin": cfg.legacy_thin_weight_class,
        "glyph_width": cfg.glyph_width,
        "version_str": cfg.version_str,
        "beta": cfg.beta,
        "apply_fea_file": cfg.apply_fea_file,
    }


def base_inputs() -> list[Path]:
    """Committed sources every Maple font is built from."""
    return [
        SRC / "MapleMono.designspace",
        SRC / "MapleMono-Italic.designspace",
        *sorted(SRC.glob("*.ufo")),
        SRC / "features",
    ]


def prune(directory: Path, keep: list[Path], pattern: str = "*") -> None:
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
