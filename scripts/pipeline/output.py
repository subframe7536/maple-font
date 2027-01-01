"""The Output interface and shared base configuration/inputs for Maple fonts.

An output type is an Output subclass under ``scripts/pipeline/format/``. It names
itself, says which outputs it reads, where its files go and what config changes
should rebuild it. ``build.py`` does the rest.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.config.normalize import normalize_feature_freeze
from scripts.pipeline.paths import SRC, static_paths
from scripts.utils.version import tool_versions

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig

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
    def postprocess(self, layout: Layout, executor: Executor) -> None:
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
        """OutputPlanner of the same group are built by one call to ``build_all``."""
        return type(self)

    @classmethod
    def postprocess_all(
        cls, outputs: list[Output], layout: Layout, executor: Executor
    ) -> None:
        """Build several outputs of this group. Override when they share work."""
        for output in outputs:
            output.postprocess(layout, executor)

    def static_paths(
        self, directory: Path, prefix: str, extension: str = ".ttf"
    ) -> list[Path]:
        return static_paths(directory, prefix, self.cfg, extension)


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
                "custom_tag",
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
        "normal_implied": sorted(cfg.feature.normal_implied),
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
