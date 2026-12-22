"""Compile the committed Designspace sources with gftools.

One gftools run builds every requested base format (variable, TTF, OTF), so this
is shared by the ``variable``, ``ttf`` and ``otf`` outputs.
"""

from __future__ import annotations

import shutil
from functools import partial
from typing import TYPE_CHECKING, Any

from scripts.config.normalize import normalize_feature_freeze
from scripts.feature.apply import prepare_designspace_features
from scripts.feature.compiler import generate_fea_string
from scripts.font_ops.designspace import (
    SourceStyle,
    matches_canonical_designspace,
    materialize_prepared_source,
    prepare_designspace_source,
)
from scripts.pipeline.builder import compile_fontmake_formats, compile_googlefonts
from scripts.pipeline.cache import CompileCache
from scripts.pipeline.outputs import (
    OUT,
    SRC,
    TEMP,
    base_inputs,
    base_key,
    feature_file,
    require_files,
    static_files,
    target_styles,
)
from scripts.utils.hashing import hash_json
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Output


RAW = TEMP / "fontmake"


def _can_reuse_sources(cfg: ResolvedConfig) -> bool:
    freeze = normalize_feature_freeze(cfg.feature_freeze, cfg.enable_ligature)
    return (
        not cfg.get_width_name()
        and cfg.line_height == 1
        and not cfg.apply_fea_file
        and not cfg.feature.standard_zero
        and freeze.get("calt") == "1"
        and all(value == "0" for tag, value in freeze.items() if tag != "calt")
        and cfg.enable_ligature
        and not cfg.feature.normal
        and cfg.infinite_arrow
        and not cfg.remove_tag_liga
    )


def _prepare_source(cfg: ResolvedConfig, style: SourceStyle) -> Path:
    set_log_task("prepare")
    italic = style == "italic"
    path = SRC / ("MapleMono-Italic.designspace" if italic else "MapleMono.designspace")
    if _can_reuse_sources(cfg) and matches_canonical_designspace(
        path, generate_fea_string(is_italic=italic), cfg.weight_mapping, cfg.family_name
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
        line_height=cfg.line_height,
        family_name=cfg.family_name,
    )
    prepare_designspace_features(
        cfg,
        prepared.designspace,
        issue_fea_dir=str(OUT),
        is_italic=italic,
        fea_path=str(feature_file(italic)),
    )
    return materialize_prepared_source(prepared, RAW / "prepared" / style)


def prepare_fontmake_sources(
    cfg: ResolvedConfig, executor: Executor
) -> dict[SourceStyle, Path]:
    started = log_task(TaskName.PREPARE, "Prepare font sources")
    shutil.rmtree(RAW / "prepared", ignore_errors=True)
    styles: tuple[SourceStyle, ...] = ("regular", "italic")
    paths = executor.map(partial(_prepare_source, cfg), styles)
    sources = dict(zip(styles, paths, strict=True))
    log_task_complete(started, f"{len(sources)} sources")
    return sources


# Config that only changes how compiled fonts are post-processed.
_POSTPROCESS_ONLY = frozenset(
    {
        "font_version",
        "codepoint_alias",
        "legacy_thin",
        "version_str",
        "beta",
    }
)


def raw_products(cfg: ResolvedConfig, names: Sequence[str]) -> dict[str, list[Path]]:
    """Where gftools output for each format is collected before post-processing."""
    return {
        name: (
            [RAW / name / "regular.ttf", RAW / name / "italic.ttf"]
            if name == "variable"
            else static_files(RAW / name, cfg.family_name_compact, cfg, f".{name}")
        )
        for name in names
    }


def _compile_key(cfg: ResolvedConfig, fmt: str) -> str:
    payload: dict[str, Any] = {
        "config": {
            name: value
            for name, value in base_key(cfg).items()
            if name not in _POSTPROCESS_ONLY
        },
        "format": fmt,
    }
    if fmt != "variable":
        payload["styles"] = target_styles(cfg)
    return hash_json(payload)


def compile_fonts(
    cfg: ResolvedConfig, stale: Sequence[Output], executor: Executor
) -> None:
    """Compile every stale variable, TTF and OTF output with one gftools run.

    The raw fonts land in ``raw_products``; each output then names and tidies its own.
    """
    fonts = [output for output in stale if output.compiled]
    if not fonts:
        return
    names = [font.name for font in fonts]
    started_at = log_task(
        TaskName.GFTOOLS, "Build %s", ", ".join(font.dirname() for font in fonts)
    )
    products = raw_products(cfg, names)
    cache = CompileCache(cfg)
    keys = {name: _compile_key(cfg, name) for name in names}
    reused: list[str] = []
    missing_formats: list[str] = []
    inputs = base_inputs(googlefonts=cfg.googlefonts)
    for name in names:
        if cache.restore(keys[name], {name: products[name]}, inputs):
            reused.append(name)
        else:
            missing_formats.append(name)
    if reused:
        logger.info("Reuse compiled gftools outputs: %s", ", ".join(reused))
    if missing_formats:
        for fmt in missing_formats:
            for path in products[fmt]:
                path.unlink(missing_ok=True)
        if cfg.googlefonts:
            compile_googlefonts(
                SRC, RAW, {fmt: products[fmt] for fmt in missing_formats}, cfg.pool_size
            )
        else:
            prepared = prepare_fontmake_sources(cfg, executor)
            compile_fontmake_formats(
                prepared,
                missing_formats,
                output_dir=RAW,
                width_transform=(cfg.get_target_width(), cfg.glyph_width)
                if cfg.get_width_name()
                else None,
                target_styles=target_styles(cfg),
                worker_budget=cfg.pool_size,
            )
        for fmt in missing_formats:
            require_files(products[fmt], f"gftools {fmt}")
            cache.save(keys[fmt], {fmt: products[fmt]})
    log_task_complete(
        started_at, ", ".join(f"{f.dirname()}: {len(products[f.name])}" for f in fonts)
    )
