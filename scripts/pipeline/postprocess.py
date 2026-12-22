"""What happens to fonts after gftools has compiled them."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from scripts.font_ops.fonttools import save_font_atomic
from scripts.font_ops.metadata import set_meta_table, set_monospace_metadata
from scripts.font_ops.metrics import verify_glyph_width
from scripts.font_ops.names import sync_head_font_revision
from scripts.font_ops.opentype import alias_codepoints
from scripts.pipeline.compile import raw_products
from scripts.utils.process import run_jobs

if TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.font_ops.fonttools import TTFont


def finish_font(cfg: ResolvedConfig, font: TTFont, output: Path) -> Path:
    """Metadata every compiled font gets; gftools owns STAT, fvar and dropout."""
    alias_codepoints(font, cfg.codepoint_alias)
    set_monospace_metadata(font)
    verify_glyph_width(font, cfg.get_valid_glyph_width_list(), output.name)
    sync_head_font_revision(font, cfg.font_version)
    set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
    return save_font_atomic(font, output)


def postprocess_compiled(
    cfg: ResolvedConfig,
    name: str,
    postprocess: Callable[[Path, Path], Path],
    directory: Path,
    executor: Executor,
) -> None:
    """Call ``postprocess(raw_font, directory)`` for every compiled font of ``name``."""
    directory.mkdir(parents=True, exist_ok=True)
    jobs = [
        partial(postprocess, raw, directory) for raw in raw_products(cfg, [name])[name]
    ]
    run_jobs(executor, call, jobs)


def call(job: partial[Path]) -> Path:
    """Run one prepared job; module-level so process pools can pickle it."""
    return job()
