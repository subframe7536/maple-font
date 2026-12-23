"""Paths, style lists and the interface every output type implements.

An output type is an Output subclass under ``scripts/pipeline/format/``. It names
itself, says which outputs it reads, where its files go and what config changes
should rebuild it. ``build.py`` does the rest.
"""

from __future__ import annotations

import plistlib
from abc import ABC, abstractmethod
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.config.normalize import normalize_feature_freeze
from scripts.font_ops.designspace import read_default_source_vertical_metric
from scripts.utils.version import tool_versions

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig

SRC = Path("sources")
OUT = Path("fonts")
CACHE = OUT / ".cache"
TEMP = CACHE / "temp"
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


class Output(ABC):
    """One kind of output: a directory of font files that the build can produce.

    An output says where it lives, what it is made from, which files it owns and
    what should rebuild it. ``build.py`` decides when to build it.
    """

    name: str
    # Files in the directory that match this and are not owned are removed.
    prune_pattern = "*"
    # True for fonts that gftools compiles from the committed sources.
    compiled = False

    def __init__(self, cfg: ResolvedConfig) -> None:
        self.cfg = cfg

    @abstractmethod
    def dirname(self) -> str:
        """Directory name below ``fonts/``."""

    @abstractmethod
    def files(self, directory: Path) -> list[Path]:
        """Every file this output owns inside ``directory``."""

    @abstractmethod
    def key(self) -> dict[str, Any]:
        """Config that changes this output. What it is made from is added by the caller."""

    @abstractmethod
    def build(self, layout: Layout, executor: Executor) -> None:
        """Write the files, reading what this output is made from through ``layout``."""

    def deps(self) -> tuple[str, ...]:
        """Names of the outputs this one is made from."""
        return ()

    def inputs(self) -> list[Path]:
        """Files and directories whose modification time can make this output stale."""
        return base_inputs(googlefonts=self.cfg.googlefonts)

    def force_rebuild(self) -> bool:
        """True when this output must bypass the cache and rebuild."""
        return False

    @property
    def group(self) -> type[Output]:
        """Outputs of the same group are built by one call to ``build_all``."""
        return type(self)

    @classmethod
    def build_all(
        cls, outputs: list[Output], layout: Layout, executor: Executor
    ) -> None:
        """Build several outputs of this group. Override when they share work."""
        for output in outputs:
            output.build(layout, executor)

    def static_files(
        self, directory: Path, prefix: str, extension: str = ".ttf"
    ) -> list[Path]:
        return static_files(directory, prefix, self.cfg, extension)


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
def vertical_metric(italic: bool = False) -> tuple[int, int]:
    """Ascender and descender of the committed sources, before any line-height scaling."""
    path = SRC / ("MapleMono-Italic.designspace" if italic else "MapleMono.designspace")
    metric = read_default_source_vertical_metric(path)
    if metric is None:
        raise FileNotFoundError(f"{path} has no default source")
    return metric


def base_key(cfg: ResolvedConfig) -> dict[str, Any]:
    """Config that shapes every Maple font (variable, TTF and OTF)."""
    record = cfg.to_build_record()
    if cfg.googlefonts:
        return record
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
        "compiler": tool_versions(
            "fontmake", "fonttools", "gftools", "ninja", "skia-pathops", "ufo2ft"
        ),
        "feature_freeze": normalize_feature_freeze(
            cfg.feature_freeze, cfg.enable_ligature
        ),
        "normal": cfg.feature.normal,
        "legacy_thin": cfg.legacy_thin_weight_class,
        "glyph_width": cfg.glyph_width,
        "version_str": cfg.version_str,
        "beta": cfg.beta,
        "apply_fea_file": cfg.apply_fea_file,
        "googlefonts": cfg.googlefonts,
    }


def base_inputs(*, googlefonts: bool = False) -> list[Path]:
    """Committed sources every Maple font is built from."""
    return [
        *([SRC / "config.yaml"] if googlefonts else []),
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
