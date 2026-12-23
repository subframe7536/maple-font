"""Compile the committed Designspace sources with gftools.

One gftools run builds every requested base format (variable, TTF, OTF), so this
is shared by the ``variable``, ``ttf`` and ``otf`` outputs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scripts.pipeline.cache import CompileCache, InstanceUfoCache
from scripts.pipeline.compiler.gftools import (
    compile_formats,
    compile_googlefonts,
)
from scripts.pipeline.compiler.sources import preprocess_sources
from scripts.pipeline.output import Output, base_inputs, base_key
from scripts.pipeline.paths import (
    SRC,
    TEMP,
    require_files,
    static_paths,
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

RAW = TEMP / "gftools"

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


def compiled_paths(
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
            products[name] = static_paths(RAW / name, "MapleMono", cfg, f".{name}")
    return products


def _instance_ufo_key(cfg: ResolvedConfig) -> str:
    return hash_json(
        {
            name: value
            for name, value in base_key(cfg).items()
            if name not in _POSTPROCESS_ONLY
        }
    )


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

    The raw fonts land in ``compiled_paths``; each output then names and tidies its own.
    """
    fonts = [output for output in stale if output.compiled]
    if not fonts:
        return
    if cfg.googlefonts:
        _compile_googlefonts(cfg, fonts)
        return
    cache = CompileCache(cfg)
    instance_cache = InstanceUfoCache(cfg, code_mtime=cache.code_mtime)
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
        _compile_ttf_styles(
            cfg,
            missing_ttf_styles,
            executor,
            cache=cache,
            instance_cache=instance_cache,
            inputs=inputs,
            inputs_mtime=inputs_mtime,
        )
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
    products = compiled_paths(cfg, names)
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
        prepared = preprocess_sources(
            cfg, executor, preprocessed_dir=RAW / "preprocessed"
        )
        set_log_task(TaskName.GFTOOLS)
        compile_formats(
            prepared,
            missing_formats,
            output_dir=RAW,
            width_transform=(cfg.get_target_width(), cfg.glyph_width)
            if cfg.get_width_name()
            else None,
            target_styles=target_styles(cfg),
            instance_cache=instance_cache,
            instance_cache_key=_instance_ufo_key(cfg),
            instance_inputs=inputs,
            instance_inputs_mtime=inputs_mtime,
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


def _compile_googlefonts(cfg: ResolvedConfig, fonts: Sequence[Output]) -> None:
    names = [font.name for font in fonts]
    started_at = log_task(
        TaskName.GFTOOLS,
        "Build %s",
        ", ".join(font.dirname() for font in fonts),
    )
    products = compiled_paths(cfg, names)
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
    products = compiled_paths(cfg, ["ttf"], styles_by_format={"ttf": styles})["ttf"]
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
    instance_cache: InstanceUfoCache,
    inputs: list[Path],
    inputs_mtime: int | None,
) -> None:
    started_at = log_task(TaskName.GFTOOLS, "Build TTF styles: %s", ", ".join(styles))
    products = compiled_paths(cfg, ["ttf"], styles_by_format={"ttf": styles})["ttf"]
    product_by_style = dict(zip(styles, products, strict=True))
    prepared = preprocess_sources(cfg, executor, preprocessed_dir=RAW / "preprocessed")
    set_log_task(TaskName.GFTOOLS)
    compile_formats(
        prepared,
        ["ttf"],
        output_dir=RAW,
        width_transform=(cfg.get_target_width(), cfg.glyph_width)
        if cfg.get_width_name()
        else None,
        target_styles=styles,
        instance_cache=instance_cache,
        instance_cache_key=_instance_ufo_key(cfg),
        instance_inputs=inputs,
        instance_inputs_mtime=inputs_mtime,
    )
    for style, product in product_by_style.items():
        require_files([product], f"gftools TTF {style}")
        cache.save(_compile_key(cfg, "ttf", [style]), {"ttf": [product]})
    log_task_complete(started_at, f"{len(styles)} TTF styles")


__all__ = ["RAW", "compile_fonts", "compiled_paths"]
