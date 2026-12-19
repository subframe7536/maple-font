from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.pipeline.compiler import (
    FontmakeBranchJob,
    GoogleFontsProviderRequest,
    compile_fontmake_branches,
    compile_googlefonts_provider,
)

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.cache.instances import InstanceCache
    from scripts.pipeline.sources import FontmakeBuildContext

CompilerRoute = Literal["gftools-raw-recipe", "gftools-official-provider"]


def resolve_compiler_route(*, googlefonts: bool) -> CompilerRoute:
    """Select the compiler route strictly from explicit --googlefonts.

    Only explicit ``--googlefonts`` uses the official gftools Google Fonts recipe
    provider; all other CLI invocations (including equivalent explicit ``--format``
    flags and standalone ``--qa``) use Maple's raw recipe.
    """
    return "gftools-official-provider" if googlefonts else "gftools-raw-recipe"


def resolve_config_compiler_route(font_config: ResolvedConfig) -> CompilerRoute:
    """Resolve the compiler route for both runtime execution and cache identity."""
    return resolve_compiler_route(googlefonts=font_config.googlefonts)


def compile_fontmake_formats(
    context: FontmakeBuildContext,
    build_formats: tuple[Literal["variable", "ttf", "otf"], ...],
    executor: Executor | None = None,
    *,
    target_styles: list[str] | None = None,
    production_names: bool = True,
    worker_budget: int | None = None,
    googlefonts: bool = False,
    compiler_route: CompilerRoute | None = None,
    instance_cache: InstanceCache | None = None,
) -> CompilerRoute:
    """Compile all requested formats via the selected compiler route."""
    route = compiler_route or resolve_compiler_route(googlefonts=googlefonts)
    if route == "gftools-official-provider":
        compile_googlefonts_provider(
            GoogleFontsProviderRequest(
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

    variable_jobs: list[FontmakeBranchJob] = []
    if "variable" in build_formats:
        variable_jobs = [
            FontmakeBranchJob(
                designspace_path=Path(source.designspace_path),
                output="variable",
                target=context.raw_variable_dir / f"{source.style}.ttf",
                source_label=source.style,
                width_transform=context.width_transform,
                production_names=production_names,
            )
            for source in context.sources
        ]

    static_jobs: list[FontmakeBranchJob] = []
    if "ttf" in build_formats or "otf" in build_formats:
        # Allocate the full worker budget to static Ninja graphs; variable jobs
        # run in their own short phase first so static builds never stay locked
        # to a reduced -j budget after variable compilation finishes.
        budget = max(1, worker_budget or 1)
        workers, extra = divmod(budget, max(1, len(context.sources)))
        build_ttf = "ttf" in build_formats
        combined = build_ttf and "otf" in build_formats
        for index, source in enumerate(context.sources):
            static_jobs.append(
                FontmakeBranchJob(
                    designspace_path=Path(source.designspace_path),
                    output="ttf" if build_ttf else "otf",
                    target=context.raw_ttf_dir if build_ttf else context.raw_otf_dir,
                    otf_target=context.raw_otf_dir if combined else None,
                    interpolate=static_interpolate,
                    source_label=source.style,
                    instance_cache=instance_cache,
                    width_transform=context.width_transform,
                    production_names=production_names,
                    ninja_workers=max(1, workers + (index < extra)),
                )
            )
    if variable_jobs:
        compile_fontmake_branches(variable_jobs, use_processes=True, executor=executor)
    if static_jobs:
        compile_fontmake_branches(static_jobs, use_processes=True, executor=executor)
    return "gftools-raw-recipe"


__all__ = [
    "CompilerRoute",
    "compile_fontmake_formats",
    "resolve_compiler_route",
    "resolve_config_compiler_route",
]
