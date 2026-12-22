"""``fonts/Woff2``: web fonts converted from the plain (unhinted) static TTFs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scripts.font_ops.conversion import convert_to_web
from scripts.pipeline import ttf
from scripts.pipeline.outputs import (
    base_inputs,
    require_files,
    static_files,
    target_styles,
)
from scripts.utils.logging import TaskName, log_task, log_task_complete

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Layout

name = "woff2"
extension = ".woff2"


def dirname(cfg: ResolvedConfig) -> str:
    return "Woff2"


def deps(cfg: ResolvedConfig) -> tuple[str, ...]:
    return ("ttf",)


def files(cfg: ResolvedConfig, directory: Path) -> list[Path]:
    return static_files(directory, cfg.family_name_compact, cfg, extension)


def key(cfg: ResolvedConfig) -> dict[str, Any]:
    return {"styles": target_styles(cfg)}


def inputs(cfg: ResolvedConfig) -> list[Path]:
    return base_inputs()


def build(cfg: ResolvedConfig, layout: Layout, executor: Executor) -> None:
    started_at = log_task(TaskName.WOFF2, "Convert static TTF to WOFF2")
    font_paths = ttf.files(cfg, layout["ttf"])
    require_files(font_paths, "WOFF2 input")
    converted = convert_to_web(
        font_paths, output_dir=layout[name], flavor="woff2", executor=executor
    )
    log_task_complete(started_at, f"{len(converted)} fonts")
