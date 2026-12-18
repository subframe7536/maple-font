from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.font_ops.glyphs import (
    FontmakeBranchJob,
    GoogleFontsProviderRequest,
    compile_fontmake_branches,
    compile_googlefonts_provider,
)

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.pipeline.sources import FontmakeBuildContext


def _can_use_googlefonts_provider(
    context: FontmakeBuildContext,
    config_yaml_path: Path | None,
) -> bool:
    return (
        config_yaml_path is not None
        and config_yaml_path.is_file()
        and bool(context.sources)
        and all(source.style in {"regular", "italic"} for source in context.sources)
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
) -> None:
    """Compile all requested formats via the official Google Fonts provider or fallback."""
    if _can_use_googlefonts_provider(context, config_yaml_path):
        assert config_yaml_path is not None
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
        return

    static_interpolate: bool | str = True
    if target_styles is not None:
        style_pattern = "|".join(re.escape(style) for style in target_styles)
        static_interpolate = rf".* (?:{style_pattern})"

    compile_fontmake_branches(
        [
            FontmakeBranchJob(
                designspace_path=Path(source.designspace_path),
                output=build_format,
                target=(
                    context.raw_variable_dir / f"{source.style}.ttf"
                    if build_format == "variable"
                    else {
                        "ttf": context.raw_ttf_dir,
                        "otf": context.raw_otf_dir,
                    }[build_format]
                ),
                interpolate=False if build_format == "variable" else static_interpolate,
                source_label=source.style,
                width_transform=context.width_transform,
                production_names=production_names,
            )
            for build_format in build_formats
            for source in context.sources
        ],
        use_processes=True,
        executor=executor,
    )


__all__ = ["compile_fontmake_formats"]
