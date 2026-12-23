"""Static TrueType output."""

from __future__ import annotations

from shutil import copy2
from typing import TYPE_CHECKING, Any

from scripts.font_ops.names import parse_style_name, update_font_names
from scripts.pipeline.format.compiled_base import Compiled
from scripts.pipeline.output import base_key
from scripts.pipeline.paths import OUT, styles, target_styles
from scripts.utils.hashing import hash_json

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.font_ops.fonttools import TTFont
    from scripts.pipeline.cache import BuildCache
    from scripts.pipeline.output import Layout


class Ttf(Compiled):
    name = "ttf"

    def __init__(self, cfg: ResolvedConfig) -> None:
        super().__init__(cfg)
        self.styles_to_build = list(styles(cfg))

    def dirname(self) -> str:
        return self.name.upper()

    def files(self, directory: Path) -> list[Path]:
        return self.static_paths(
            directory, self.cfg.family_name_compact, f".{self.name}"
        )

    def key(self) -> dict[str, Any]:
        return {"base": base_key(self.cfg), "styles": target_styles(self.cfg)}

    def style_cache_name(self, style: str) -> str:
        return f"{self.name}:{style}"

    def style_cache_key(self, style: str) -> str:
        return hash_json({"base": base_key(self.cfg), "style": style})

    def style_file(self, directory: Path, style: str) -> Path:
        return directory / f"{self.cfg.family_name_compact}-{style}.ttf"

    def configured_styles(self) -> list[str]:
        return list(styles(self.cfg))

    def cache_records(self) -> dict[str, str]:
        return {
            self.style_cache_name(style): self.style_cache_key(style)
            for style in self.configured_styles()
        }

    def public_style_is_fresh(
        self,
        cache: BuildCache,
        style: str,
        inputs: list[Path],
        inputs_mtime: int | None = None,
    ) -> bool:
        return cache.is_valid(
            self.style_cache_name(style),
            self.style_cache_key(style),
            [self.style_file(OUT / self.dirname(), style)],
            inputs,
            inputs_mtime=inputs_mtime,
        )

    def postprocess(self, layout: Layout, executor: Executor) -> None:
        directory = layout[self.name]
        public_directory = OUT / self.dirname()
        if directory != public_directory:
            directory.mkdir(parents=True, exist_ok=True)
            for style in self.configured_styles():
                if style not in self.styles_to_build:
                    copy2(
                        self.style_file(public_directory, style),
                        self.style_file(directory, style),
                    )
        super().postprocess(layout, executor)

    def output_name(self, raw: Path) -> str:
        if self.cfg.googlefonts:
            return raw.name
        style = raw.stem.rsplit("-", 1)[-1]
        return f"{self.cfg.family_name_compact}-{style}{raw.suffix}"

    def update_metadata(self, font: TTFont, raw: Path) -> None:
        cfg = self.cfg
        style = raw.stem.rsplit("-", 1)[-1]
        suffix, subfamily, preferred, skip, _ = parse_style_name(style)
        update_font_names(
            font,
            cfg,
            family_name=cfg.family_name + suffix,
            style_name=subfamily,
            full_name=f"{cfg.family_name} {preferred}",
            postscript_name=f"{cfg.family_name_compact}-{style}",
            is_skip_subfamily=skip,
            preferred_family_name=cfg.family_name,
            preferred_style_name=preferred,
        )
        weight = style.removesuffix("Italic").lower() or "regular"
        weight_class = cfg.weight_mapping[weight]
        if cfg.legacy_thin_weight_class and weight in {"thin", "extralight"}:
            weight_class = 250 if weight == "thin" else 275
        font.table("OS/2").usWeightClass = weight_class
