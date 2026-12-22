"""Variable, TTF and OTF fonts come from one gftools run; this is what they share."""

from __future__ import annotations

import shutil
from abc import abstractmethod
from functools import partial
from typing import TYPE_CHECKING, cast

from scripts.font_ops.fonttools import TTFont, save_font_atomic
from scripts.font_ops.metadata import set_meta_table, set_monospace_metadata
from scripts.font_ops.metrics import verify_glyph_width
from scripts.font_ops.names import sync_head_font_revision
from scripts.font_ops.opentype import alias_codepoints
from scripts.pipeline.cache import CompileCache
from scripts.pipeline.compile import compile_fontmake_formats, prepare_fontmake_sources
from scripts.pipeline.outputs import (
    TEMP,
    Output,
    base_inputs,
    base_key,
    static_files,
    target_styles,
)
from scripts.utils.hashing import hash_json
from scripts.utils.logging import TaskName, log_task, log_task_complete, logger
from scripts.utils.process import run_jobs

if TYPE_CHECKING:
    from collections.abc import Sequence
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout

# Config that only changes how compiled fonts are post-processed.
_POSTPROCESS_ONLY = frozenset(
    {"font_version", "codepoint_alias", "legacy_thin", "version_str", "beta"}
)


class BaseFormat(Output):
    """An output that gftools compiles and Maple then names and tidies."""

    builds_first = True

    @property
    def group(self) -> type[Output]:
        return BaseFormat

    def inputs(self) -> list[Path]:
        return base_inputs()

    @abstractmethod
    def postprocess(self, raw_path: Path, directory: Path) -> Path:
        """Name and tidy one compiled font and save it into ``directory``."""

    def finish(self, font: TTFont, output: Path) -> Path:
        """Metadata every compiled font gets; gftools owns STAT, fvar and dropout."""
        cfg = self.cfg
        alias_codepoints(font, cfg.codepoint_alias)
        set_monospace_metadata(font)
        verify_glyph_width(font, cfg.get_valid_glyph_width_list(), output.name)
        sync_head_font_revision(font, cfg.font_version)
        set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
        return save_font_atomic(font, output)

    def build(self, layout: Layout, executor: Executor) -> None:
        BaseFormat.build_all([self], layout, executor)

    @classmethod
    def build_all(
        cls, outputs: list[Output], layout: Layout, executor: Executor
    ) -> None:
        """Compile all requested formats once, then post-process every font."""
        fonts = cast("list[BaseFormat]", outputs)
        cfg = fonts[0].cfg
        names = [font.name for font in fonts]
        started_at = log_task(
            TaskName.GFTOOLS, "Build %s", ", ".join(f.dirname() for f in fonts)
        )
        try:
            raw = cls.compile(cfg, names, executor)
            jobs = []
            for font in fonts:
                layout[font.name].mkdir(parents=True, exist_ok=True)
                jobs.extend(
                    partial(font.postprocess, path, layout[font.name])
                    for path in raw[font.name]
                )
            # One job list for all formats, so they share the executor without waiting.
            run_jobs(executor, run_job, jobs)
        finally:
            shutil.rmtree(TEMP / "fontmake", ignore_errors=True)
        log_task_complete(
            started_at, ", ".join(f"{f.dirname()}: {len(raw[f.name])}" for f in fonts)
        )

    @staticmethod
    def raw_products(
        cfg: ResolvedConfig, names: Sequence[str]
    ) -> dict[str, list[Path]]:
        """Where gftools output for each format is collected before post-processing."""
        raw = TEMP / "fontmake"
        return {
            name: (
                [raw / name / "regular.ttf", raw / name / "italic.ttf"]
                if name == "variable"
                else static_files(raw / name, cfg.family_name_compact, cfg, f".{name}")
            )
            for name in names
        }

    @classmethod
    def compile(
        cls, cfg: ResolvedConfig, names: Sequence[str], executor: Executor
    ) -> dict[str, list[Path]]:
        """Return the raw compiler output per format, compiling only when needed."""
        products = cls.raw_products(cfg, names)
        key = hash_json(
            {
                "config": {
                    name: value
                    for name, value in base_key(cfg).items()
                    if name not in _POSTPROCESS_ONLY
                },
                "formats": sorted(names),
                "styles": target_styles(cfg),
            }
        )
        cache = CompileCache(cfg)
        if cache.restore(key, products, base_inputs()):
            logger.info("Reuse compiled gftools outputs: %s", ", ".join(names))
            return products

        prepared = prepare_fontmake_sources(cfg, executor)
        compile_fontmake_formats(
            prepared,
            names,
            target_styles=target_styles(cfg),
            worker_budget=cfg.pool_size,
        )
        for fmt, paths in products.items():
            missing = [path for path in paths if not path.is_file()]
            if missing:
                raise FileNotFoundError(
                    f"gftools {fmt} did not produce: {', '.join(map(str, missing))}"
                )
        cache.save(key, products)
        return products


def run_job(job: partial[Path]) -> Path:
    """Call a prepared post-processing job; module-level so process pools can pickle it."""
    return job()
