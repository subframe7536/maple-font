"""``fonts/Woff2``: web fonts converted from the plain (unhinted) static TTFs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scripts.font_ops.conversion import convert_to_web
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.outputs import Output, base_inputs, require_files, target_styles
from scripts.utils.logging import TaskName, log_task, log_task_complete

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.pipeline.outputs import Layout


class Woff2(Output):
    name = "woff2"

    def dirname(self) -> str:
        return "Woff2"

    def deps(self) -> tuple[str, ...]:
        return ("ttf",)

    def files(self, directory: Path) -> list[Path]:
        return self.static_files(directory, self.cfg.family_name_compact, ".woff2")

    def key(self) -> dict[str, Any]:
        return {"styles": target_styles(self.cfg)}

    def inputs(self) -> list[Path]:
        return base_inputs()

    def build(self, layout: Layout, executor: Executor) -> None:
        started_at = log_task(TaskName.WOFF2, "Convert static TTF to WOFF2")
        fonts = Ttf(self.cfg).files(layout["ttf"])
        require_files(fonts, "WOFF2 input")
        converted = convert_to_web(
            fonts, output_dir=layout[self.name], flavor="woff2", executor=executor
        )
        log_task_complete(started_at, f"{len(converted)} fonts")
