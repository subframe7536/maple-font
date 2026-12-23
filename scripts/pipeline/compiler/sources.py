"""Prepare Designspace and UFO sources before invoking gftools."""

from __future__ import annotations

import shutil
from functools import partial
from typing import TYPE_CHECKING

from scripts.config.normalize import normalize_feature_freeze
from scripts.feature.apply.fonts import prepare_designspace_features
from scripts.feature.compiler import generate_fea_string
from scripts.font_ops.designspace import (
    SourceStyle,
    matches_canonical_designspace,
    materialize_prepared_source,
    prepare_designspace_source,
)
from scripts.pipeline.paths import OUT, SRC, feature_path
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig


def _can_reuse_sources(cfg: ResolvedConfig) -> bool:
    freeze = normalize_feature_freeze(cfg.feature_freeze, cfg.enable_ligature)
    return (
        not cfg.get_width_name()
        and not cfg.apply_fea_file
        and not cfg.feature.standard_zero
        and freeze.get("calt") == "1"
        and all(value == "0" for tag, value in freeze.items() if tag != "calt")
        and cfg.enable_ligature
        and not cfg.feature.normal
        and cfg.infinite_arrow
        and not cfg.remove_tag_liga
    )


def _preprocess_source(
    cfg: ResolvedConfig, preprocessed_dir: Path, style: SourceStyle
) -> Path:
    set_log_task("prepare")
    italic = style == "italic"
    path = SRC / ("MapleMono-Italic.designspace" if italic else "MapleMono.designspace")
    if _can_reuse_sources(cfg) and matches_canonical_designspace(
        path, generate_fea_string(is_italic=italic), cfg.weight_mapping
    ):
        logger.debug("Reuse canonical source: %s", path.name)
        return path

    logger.debug("Prepare source: %s", path.name)
    prepared = prepare_designspace_source(
        path,
        style,
        target_width=cfg.get_target_width() if cfg.get_width_name() else None,
        original_ref_width=cfg.glyph_width,
        weight_mapping=cfg.weight_mapping,
    )
    prepare_designspace_features(
        cfg,
        prepared.designspace,
        issue_fea_dir=str(OUT),
        is_italic=italic,
        fea_path=str(feature_path(italic)),
    )
    return materialize_prepared_source(prepared, preprocessed_dir / style)


def preprocess_sources(
    cfg: ResolvedConfig, executor: Executor, *, preprocessed_dir: Path
) -> dict[SourceStyle, Path]:
    started = log_task(TaskName.PREPARE, "Prepare font sources")
    shutil.rmtree(preprocessed_dir, ignore_errors=True)
    styles: tuple[SourceStyle, ...] = ("regular", "italic")
    paths = executor.map(partial(_preprocess_source, cfg, preprocessed_dir), styles)
    sources = dict(zip(styles, paths, strict=True))
    log_task_complete(started, f"{len(sources)} sources")
    return sources
