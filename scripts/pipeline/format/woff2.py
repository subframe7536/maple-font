"""WOFF2 output derived from static TrueType fonts."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from scripts.font_ops.conversion import convert_to_web
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.output import Output
from scripts.pipeline.paths import require_files, target_styles
from scripts.utils.logging import log_task_complete, woff2_log

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.pipeline.output import Layout


class Woff2(Output):
    name = "woff2"

    def dirname(self) -> str:
        return "Woff2"

    def deps(self) -> tuple[str, ...]:
        return ("ttf",)

    def files(self, directory: Path) -> list[Path]:
        return self.static_paths(directory, self.cfg.family_name_compact, ".woff2")

    def key(self) -> dict[str, Any]:
        return {"styles": target_styles(self.cfg)}

    def postprocess(self, layout: Layout, executor: Executor) -> None:
        started_at = time.monotonic()
        woff2_log.info("Convert static TTF to WOFF2")
        fonts = Ttf(self.cfg).files(layout["ttf"])
        require_files(fonts, "WOFF2 input")
        converted = convert_to_web(
            fonts, output_dir=layout[self.name], flavor="woff2", executor=executor
        )
        log_task_complete(started_at, f"{len(converted)} fonts")
