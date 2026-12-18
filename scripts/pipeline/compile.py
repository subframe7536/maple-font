from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.font_ops.glyphs import FontmakeBranchJob, compile_fontmake_branches

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.pipeline.sources import FontmakeBuildContext


def compile_fontmake_formats(
    context: FontmakeBuildContext,
    build_formats: tuple[Literal["variable", "ttf", "otf"], ...],
    executor: Executor | None = None,
    *,
    target_styles: list[str] | None = None,
    production_names: bool = True,
) -> None:
    """Compile all requested Fontmake branches behind one shared adapter."""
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
