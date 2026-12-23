"""Compile the committed Designspace sources with gftools.

One gftools run builds every requested base format (variable, TTF, OTF), so this
is shared by the ``variable``, ``ttf`` and ``otf`` outputs.
"""

from __future__ import annotations

import shutil
from functools import partial
from typing import TYPE_CHECKING, Any

from scripts.config.normalize import normalize_feature_freeze
from scripts.feature.apply.fonts import prepare_designspace_features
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
    styles,
    target_styles,
)
from scripts.utils.files import newest_mtime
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
        "family_name",
        "line_height",
        "font_version",
        "codepoint_alias",
        "legacy_thin",
        "version_str",
        "beta",
    }
)


def raw_products(
    cfg: ResolvedConfig,
    names: Sequence[str],
    *,
    styles_by_format: dict[str, Sequence[str]] | None = None,
) -> dict[str, list[Path]]:
    """Where gftools output for each format is collected before post-processing."""
    products: dict[str, list[Path]] = {}
    for name in names:
        selected_styles = (styles_by_format or {}).get(name)
        if name == "variable":
            products[name] = [RAW / name / "regular.ttf", RAW / name / "italic.ttf"]
        elif selected_styles is not None:
            products[name] = [
                RAW / name / f"MapleMono-{style}.{name}" for style in selected_styles
            ]
        else:
            products[name] = static_files(RAW / name, "MapleMono", cfg, f".{name}")
    return products


def _compile_key(
    cfg: ResolvedConfig,
    fmt: str,
    styles: Sequence[str] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "config": {
            name: value
            for name, value in base_key(cfg).items()
            if name not in _POSTPROCESS_ONLY
        },
        "format": fmt,
    }
    if fmt != "variable":
        payload["styles"] = list(styles) if styles is not None else target_styles(cfg)
    return hash_json(payload)


def compile_fonts(
    cfg: ResolvedConfig,
    stale: Sequence[Output],
    executor: Executor,
) -> None:
    """Compile every stale variable, TTF and OTF output with one gftools run.

    The raw fonts land in ``raw_products``; each output then names and tidies its own.
    """
    fonts = [output for output in stale if output.compiled]
    if not fonts:
        return
    if cfg.googlefonts:
        _compile_googlefonts_formats(cfg, fonts)
        return
    cache = CompileCache(cfg)
    inputs = base_inputs()
    inputs_mtime = newest_mtime(inputs) if cache.enabled else None
    ttf = next((font for font in fonts if font.name == "ttf"), None)
    other_fonts = [font for font in fonts if font.name != "ttf"]
    ttf_styles = list(getattr(ttf, "styles_to_build", [])) if ttf is not None else []
    all_ttf_styles = list(styles(cfg)) if ttf is not None else []
    missing_ttf_styles = (
        _restore_ttf_styles(
            cfg, ttf_styles, cache=cache, inputs=inputs, inputs_mtime=inputs_mtime
        )
        if ttf_styles
        else []
    )
    batch_ttf = bool(
        missing_ttf_styles and missing_ttf_styles == all_ttf_styles and other_fonts
    )
    if missing_ttf_styles and not batch_ttf:
        _compile_ttf_styles(cfg, missing_ttf_styles, executor, cache=cache)
    if not other_fonts and not batch_ttf:
        return
    names = (["ttf"] if batch_ttf else []) + [font.name for font in other_fonts]
    compile_fonts_for_log = (
        [ttf] if batch_ttf and ttf is not None else []
    ) + other_fonts
    started_at = log_task(
        TaskName.GFTOOLS,
        "Build %s",
        ", ".join(font.dirname() for font in compile_fonts_for_log),
    )
    products = raw_products(cfg, names)
    keys = {name: _compile_key(cfg, name) for name in names}
    reused: list[str] = []
    missing_formats: list[str] = []
    for name in names:
        if name == "ttf":
            # TTF raw products are keyed and restored per style below.
            missing_formats.append(name)
        elif cache.restore(
            keys[name], {name: products[name]}, inputs, inputs_mtime=inputs_mtime
        ):
            reused.append(name)
        else:
            missing_formats.append(name)
    if reused:
        logger.info("Reuse compiled gftools outputs: %s", ", ".join(reused))
    if missing_formats:
        for fmt in missing_formats:
            for path in products[fmt]:
                path.unlink(missing_ok=True)
        prepared = prepare_fontmake_sources(cfg, executor)
        compile_fontmake_formats(
            prepared,
            missing_formats,
            output_dir=RAW,
            width_transform=(cfg.get_target_width(), cfg.glyph_width)
            if cfg.get_width_name()
            else None,
            target_styles=target_styles(cfg),
        )
        for fmt in missing_formats:
            require_files(products[fmt], f"gftools {fmt}")
            if fmt == "ttf":
                for style, path in zip(ttf_styles, products[fmt], strict=True):
                    cache.save(_compile_key(cfg, "ttf", [style]), {"ttf": [path]})
            else:
                cache.save(keys[fmt], {fmt: products[fmt]})
    log_task_complete(
        started_at,
        ", ".join(
            f"{font.dirname()}: {len(products[font.name])}"
            for font in compile_fonts_for_log
        ),
    )


def _compile_googlefonts_formats(cfg: ResolvedConfig, fonts: Sequence[Output]) -> None:
    names = [font.name for font in fonts]
    started_at = log_task(
        TaskName.GFTOOLS,
        "Build %s",
        ", ".join(font.dirname() for font in fonts),
    )
    products = raw_products(cfg, names)
    for fmt in names:
        for path in products[fmt]:
            path.unlink(missing_ok=True)
    compile_googlefonts(SRC, RAW, products)
    for fmt in names:
        require_files(products[fmt], f"gftools {fmt}")
    log_task_complete(
        started_at,
        ", ".join(f"{font.dirname()}: {len(products[font.name])}" for font in fonts),
    )


def _restore_ttf_styles(
    cfg: ResolvedConfig,
    styles: Sequence[str],
    *,
    cache: CompileCache,
    inputs: list[Path],
    inputs_mtime: int | None,
) -> list[str]:
    products = raw_products(cfg, ["ttf"], styles_by_format={"ttf": styles})["ttf"]
    missing_styles: list[str] = []
    for style, product in zip(styles, products, strict=True):
        key = _compile_key(cfg, "ttf", [style])
        if cache.restore(key, {"ttf": [product]}, inputs, inputs_mtime=inputs_mtime):
            logger.info("Reuse compiled gftools TTF style: %s", style)
        else:
            product.unlink(missing_ok=True)
            missing_styles.append(style)
    return missing_styles


def _compile_ttf_styles(
    cfg: ResolvedConfig,
    styles: Sequence[str],
    executor: Executor,
    *,
    cache: CompileCache,
) -> None:
    started_at = log_task(TaskName.GFTOOLS, "Build TTF styles: %s", ", ".join(styles))
    products = raw_products(cfg, ["ttf"], styles_by_format={"ttf": styles})["ttf"]
    product_by_style = dict(zip(styles, products, strict=True))
    prepared = prepare_fontmake_sources(cfg, executor)
    compile_fontmake_formats(
        prepared,
        ["ttf"],
        output_dir=RAW,
        width_transform=(cfg.get_target_width(), cfg.glyph_width)
        if cfg.get_width_name()
        else None,
        target_styles=styles,
    )
    for style, product in product_by_style.items():
        require_files([product], f"gftools TTF {style}")
        cache.save(_compile_key(cfg, "ttf", [style]), {"ttf": [product]})
    log_task_complete(started_at, f"{len(styles)} TTF styles")
