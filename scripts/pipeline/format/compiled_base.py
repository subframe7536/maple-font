"""Shared post-processing for compiled outputs from the gftools build."""

from __future__ import annotations

from abc import abstractmethod
from functools import partial
from typing import TYPE_CHECKING

from scripts.font_ops.fonttools import load_font, save_font_atomic
from scripts.font_ops.metadata import set_meta_table
from scripts.font_ops.metrics import adjust_line_height, verify_glyph_width
from scripts.font_ops.names import sync_head_font_revision
from scripts.font_ops.opentype import alias_codepoints
from scripts.pipeline.compiler import compiled_paths
from scripts.pipeline.output import Output
from scripts.pipeline.paths import read_vertical_metric
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import run_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.font_ops.fonttools import TTFont
    from scripts.pipeline.output import Layout


class Compiled(Output):
    compiled = True

    def postprocess(self, layout: Layout, executor: Executor) -> None:
        directory = layout[self.name]
        directory.mkdir(parents=True, exist_ok=True)
        styles_to_build = getattr(self, "styles_to_build", None)
        inputs = compiled_paths(
            self.cfg,
            [self.name],
            styles_by_format=(
                {self.name: styles_to_build} if styles_to_build is not None else None
            ),
        )[self.name]
        run_jobs(executor, partial(self.postprocess_file, directory=directory), inputs)

    def output_name(self, raw: Path) -> str:
        return raw.name

    @abstractmethod
    def update_metadata(self, font: TTFont, raw: Path) -> None: ...

    def postprocess_file(self, raw: Path, directory: Path) -> Path:
        cfg = self.cfg
        set_log_task(self.name)
        output = directory / self.output_name(raw)
        with load_font(raw) as font:
            if not cfg.googlefonts:
                self.update_metadata(font, raw)
                if cfg.line_height != 1:
                    adjust_line_height(
                        font,
                        cfg.line_height,
                        read_vertical_metric(
                            raw.stem == "italic" or raw.stem.endswith("Italic")
                        ),
                    )
                if cfg.codepoint_alias:
                    alias_codepoints(font, cfg.codepoint_alias)
                # gftools 0.9.97 already emits fixed pitch, PANOSE 2/9, fsType 0
                # and correct average/max advances, including scaled widths.
                verify_glyph_width(font, cfg.get_valid_glyph_width_list(), output.name)
                sync_head_font_revision(font, cfg.font_version)
            set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
            save_font_atomic(font, output)
        logger.info("Saved %s font to %s", self.name, output)
        return output
