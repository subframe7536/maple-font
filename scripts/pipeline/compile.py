from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.config.base import default_weight_mapping
from scripts.font_ops.glyphs import (
    FontmakeBranchJob,
    GoogleFontsProviderRequest,
    compile_fontmake_branches,
    compile_googlefonts_provider,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.sources import FontmakeBuildContext

CompilerRoute = Literal["gftools-raw-recipe", "gftools-official-provider"]
_PROVIDER_ENV_VAR = "MAPLE_GFTOOLS_PROVIDER"


def resolve_compiler_route(
    *,
    config_yaml_path: Path | None,
    source_styles: tuple[str, ...] | None,
    width_transform: tuple[int, int] | None,
    weight_mapping: Mapping[str, int] | None,
    production_names: bool,
) -> CompilerRoute:
    """Select the compiler route strictly from effective inputs (never CLI aliases).

    Paths without verified artifact parity (Slim/Narrow width transforms, custom weight
    mappings, static-CJK source glyph names, or non-canonical sources) always use the
    pre-provider raw recipe. The official provider can be explicitly forced or disabled
    for controlled comparison via ``MAPLE_GFTOOLS_PROVIDER`` (``official`` | ``fallback``).
    """
    override = os.environ.get(_PROVIDER_ENV_VAR, "").strip().lower()
    if override == "fallback":
        return "gftools-raw-recipe"

    has_canonical_config = config_yaml_path is not None and config_yaml_path.is_file()
    has_canonical_sources = bool(source_styles) and all(
        style in {"regular", "italic"} for style in (source_styles or ())
    )
    has_default_weights = (
        weight_mapping is None or dict(weight_mapping) == default_weight_mapping()
    )
    is_eligible = (
        has_canonical_config
        and has_canonical_sources
        and width_transform is None
        and has_default_weights
        and production_names
    )
    if override == "official":
        if not has_canonical_config or not has_canonical_sources:
            return "gftools-raw-recipe"
        return "gftools-official-provider"
    # Default conservatively to the verified pre-provider raw recipe unless explicitly opted in.
    if not is_eligible:
        return "gftools-raw-recipe"
    return "gftools-raw-recipe"


def resolve_config_compiler_route(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> CompilerRoute:
    """Resolve the effective compiler route from ResolvedConfig + BuildRuntimeContext."""
    target_width = font_config.get_target_width()
    width_transform = (
        (target_width, font_config.glyph_width) if target_width is not None else None
    )
    production_names = not (
        bool(font_config.get_selected_cjk_entries())
        and font_config.cjk_output_format == "static"
    )
    return resolve_compiler_route(
        config_yaml_path=Path(runtime_context.src_dir) / "config.yaml",
        source_styles=("regular", "italic"),
        width_transform=width_transform,
        weight_mapping=font_config.weight_mapping,
        production_names=production_names,
    )


def compile_fontmake_formats(
    context: FontmakeBuildContext,
    build_formats: tuple[Literal["variable", "ttf", "otf"], ...],
    executor: Executor | None = None,
    *,
    target_styles: list[str] | None = None,
    production_names: bool = True,
    config_yaml_path: Path | None = None,
    worker_budget: int | None = None,
    weight_mapping: Mapping[str, int] | None = None,
    compiler_route: CompilerRoute | None = None,
) -> CompilerRoute:
    """Compile all requested formats via the selected compiler route."""
    route = compiler_route or resolve_compiler_route(
        config_yaml_path=config_yaml_path,
        source_styles=tuple(source.style for source in context.sources),
        width_transform=context.width_transform,
        weight_mapping=weight_mapping,
        production_names=production_names,
    )
    if route == "gftools-official-provider" and config_yaml_path is not None:
        compile_googlefonts_provider(
            GoogleFontsProviderRequest(
                config_yaml_path=config_yaml_path,
                sources=tuple(
                    (source.style, Path(source.designspace_path))
                    for source in context.sources
                ),
                build_formats=build_formats,
                raw_variable_dir=context.raw_variable_dir,
                raw_ttf_dir=context.raw_ttf_dir,
                raw_otf_dir=context.raw_otf_dir,
                target_styles=tuple(target_styles)
                if target_styles is not None
                else None,
                width_transform=context.width_transform,
                production_names=production_names,
                worker_budget=max(1, worker_budget or 1),
            )
        )
        return route

    static_interpolate: bool | str = True
    if target_styles is not None:
        style_pattern = "|".join(re.escape(style) for style in target_styles)
        static_interpolate = rf"^.* (?:{style_pattern})$"

    jobs = [
        FontmakeBranchJob(
            designspace_path=Path(source.designspace_path),
            output=build_format,
            target=(
                context.raw_variable_dir / f"{source.style}.ttf"
                if build_format == "variable"
                else context.raw_ttf_dir
                if build_format == "ttf"
                else context.raw_otf_dir
            ),
            interpolate=False if build_format == "variable" else static_interpolate,
            source_label=source.style,
            width_transform=context.width_transform,
            production_names=production_names,
        )
        for build_format in build_formats
        for source in context.sources
    ]
    compile_fontmake_branches(jobs, use_processes=True, executor=executor)
    return "gftools-raw-recipe"


__all__ = [
    "CompilerRoute",
    "compile_fontmake_formats",
    "resolve_compiler_route",
    "resolve_config_compiler_route",
]
