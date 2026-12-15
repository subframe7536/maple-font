from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from fontmake.font_project import CFFOptimization, FontProject
from ufo2ft.filters import (
    DecomposeTransformedComponentsFilter,
    FlattenComponentsFilter,
)

from scripts.font_ops.designspace import (
    PreparedDesignspaceSource,
    SourceStyle,
    _apply_designspace_weight_mapping,
    _apply_metrics_and_width_to_sources,
    _extract_weight_axis_mapping,
    _resolve_default_source_vertical_metric,
    materialize_prepared_source,
    prepare_designspace_source,
)
from scripts.font_ops.glyph_transform import SmartWidthThickenFilter
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import (
    create_process_executor,
    create_thread_executor,
    run_jobs,
)

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

FontmakeOutput = Literal["variable", "ttf", "otf"]


@dataclass(frozen=True, slots=True)
class FontmakeBranchJob:
    designspace_path: Path
    output: FontmakeOutput
    target: Path
    interpolate: bool | str = False
    source_label: str = ""
    width_transform: tuple[int, int] | None = None
    googlefonts: bool = False


def compile_fontmake_branches(
    jobs: list[FontmakeBranchJob],
    use_processes: bool = False,
    executor: Executor | None = None,
) -> None:
    """Compile one output format for all prepared sources in parallel."""
    if not jobs:
        return
    if executor is not None:
        run_jobs(executor, _compile_fontmake_branch, jobs)
        return
    if use_processes:
        with create_process_executor(
            len(jobs), fallback_to_threads=True
        ) as process_executor:
            run_jobs(process_executor, _compile_fontmake_branch, jobs)
        return
    with create_thread_executor(len(jobs)) as thread_executor:
        run_jobs(thread_executor, _compile_fontmake_branch, jobs)


def _fontmake_options(job: FontmakeBranchJob) -> dict[str, Any]:
    options: dict[str, Any] = {
        "output": (job.output,),
        "use_production_names": job.googlefonts,
        "autohint": False,
        "subset": False,
        "feature_writers": [],
        "generate_GDEF": False,
        "check_compatibility": True,
    }
    width_filters = (
        [SmartWidthThickenFilter(*job.width_transform)]
        if job.width_transform is not None
        else []
    )
    if job.output == "variable":
        gf_filters = (
            [FlattenComponentsFilter(), DecomposeTransformedComponentsFilter()]
            if job.googlefonts
            else []
        )
        filters = [*gf_filters, *width_filters]
        options.update(
            output_path=str(job.target),
            remove_overlaps=False,
        )
        if filters:
            options["filters"] = filters
        return options

    gf_static_filters = [FlattenComponentsFilter()] if job.googlefonts else []
    options.update(
        output_dir=str(job.target),
        interpolate=job.interpolate,
        remove_overlaps=True,
        overlaps_backend="pathops",
        filters=[
            *gf_static_filters,
            DecomposeTransformedComponentsFilter(),
            *width_filters,
        ],
    )
    if job.output == "otf":
        options["optimize_cff"] = CFFOptimization.SUBROUTINIZE
    return options


def _compile_fontmake_branch(job: FontmakeBranchJob) -> None:
    set_log_task(job.output)
    logger.debug(
        "Compiling %s source: %s",
        job.output,
        job.source_label or job.designspace_path.parent.name,
    )
    project = FontProject()
    if job.output == "variable":
        job.target.parent.mkdir(parents=True, exist_ok=True)
    else:
        job.target.mkdir(parents=True, exist_ok=True)
    project.run_from_designspace(job.designspace_path, **_fontmake_options(job))


__all__ = [
    "FontmakeBranchJob",
    "FontmakeOutput",
    "PreparedDesignspaceSource",
    "SourceStyle",
    "_apply_designspace_weight_mapping",
    "_apply_metrics_and_width_to_sources",
    "_extract_weight_axis_mapping",
    "_resolve_default_source_vertical_metric",
    "compile_fontmake_branches",
    "materialize_prepared_source",
    "prepare_designspace_source",
]
