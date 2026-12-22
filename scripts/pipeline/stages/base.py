from __future__ import annotations

import shutil
from concurrent.futures import Future, as_completed, wait
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.metrics import read_font_vertical_metric
from scripts.pipeline.artifacts import prune_stale_outputs, require_existing_files
from scripts.pipeline.base import (
    StaticPostprocessJob,
    VariablePostprocessJob,
    postprocess_static_font_job,
    postprocess_variable_font_job,
)
from scripts.pipeline.compiler import compile_fontmake_formats
from scripts.pipeline.sources import prepare_fontmake_sources
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
)

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.pipeline.plan import BaseCompileFormat
    from scripts.pipeline.session import BuildSession, ExecutionPlan


def build_base_stage(
    session: BuildSession, execution: ExecutionPlan, process_executor: Executor
) -> None:
    context = execution.context
    directories: dict[BaseCompileFormat, Path] = {
        "variable": Path(context.output_variable),
        "ttf": Path(context.output_ttf),
        "otf": Path(context.output_otf),
    }
    if execution.base_formats:
        _build_missing_base_formats(session, execution, process_executor, directories)
    else:
        _reuse_metrics(session, execution)

    for stage, directory in directories.items():
        if stage in execution.reused and stage in session.requested_stages:
            prune_stale_outputs(directory, session.base_paths(stage, context))


def _build_missing_base_formats(
    session: BuildSession,
    execution: ExecutionPlan,
    process_executor: Executor,
    directories: dict[BaseCompileFormat, Path],
) -> None:
    context = execution.context
    base_formats = execution.base_formats
    for fmt in base_formats:
        directories[fmt].mkdir(parents=True, exist_ok=True)

    temp_path = Path(context.output_dir) / "temp" / "fontmake"
    try:
        labels = {"variable": "Variable", "ttf": "TTF", "otf": "OTF"}
        format_labels = ", ".join(labels[fmt] for fmt in base_formats)
        started_at = log_task(TaskName.GFTOOLS, "Build %s", format_labels)
        products = _compile_or_restore(session, execution, process_executor, temp_path)
        # Submit all independent base postprocessing jobs together so variable,
        # TTF, and OTF share the executor without sequential barriers.
        futures_by_format: dict[BaseCompileFormat, list[Future[Path]]] = {}
        all_futures: list[Future[Path]] = []
        for fmt in base_formats:
            fmt_futures: list[Future[Path]] = []
            if fmt == "variable":
                for font_path in products[fmt]:
                    job = VariablePostprocessJob(
                        raw_path=str(font_path),
                        style="italic" if font_path.stem == "italic" else "regular",
                        font_config=session.font_config,
                        runtime_context=context,
                    )
                    fmt_futures.append(
                        process_executor.submit(postprocess_variable_font_job, job)
                    )
            else:
                for font_path in products[fmt]:
                    job = StaticPostprocessJob(
                        input_path=str(font_path),
                        output_dir=str(directories[fmt]),
                        font_config=session.font_config,
                    )
                    fmt_futures.append(
                        process_executor.submit(postprocess_static_font_job, job)
                    )
            futures_by_format[fmt] = fmt_futures
            all_futures.extend(fmt_futures)

        try:
            for future in as_completed(all_futures):
                future.result()
        except BaseException:
            running = [
                future
                for future in all_futures
                if not future.cancel() and not future.done()
            ]
            if running:
                wait(running)
            raise

        summary = []
        for fmt in base_formats:
            built = [future.result() for future in futures_by_format[fmt]]
            expected = session.base_paths(fmt, context)
            prune_stale_outputs(directories[fmt], expected)
            session.cache.mark_stage_rebuilt(fmt, expected)
            summary.append(f"{labels[fmt]}: {len(built)}")
        log_task_complete(started_at, ", ".join(summary))
    finally:
        shutil.rmtree(temp_path, ignore_errors=True)


def _compile_or_restore(
    session: BuildSession,
    execution: ExecutionPlan,
    process_executor: Executor,
    temp_path: Path,
) -> dict[str, list[Path]]:
    """Restore one complete builder invocation, or prepare and compile it."""
    context = execution.context
    products: dict[str, list[Path]] = {
        fmt: [
            temp_path / fmt / name
            for name in (
                ("regular.ttf", "italic.ttf")
                if fmt == "variable"
                else [path.name for path in session.base_paths(fmt, context)]
            )
        ]
        for fmt in execution.base_formats
    }
    if session.cache.restore_compilation(products):
        logger.info("Reuse compiled gftools outputs: %s", ", ".join(products))
        if session.font_config.line_height != 1 or session.plan.cjk_mode:
            context.resolved_vertical_metric = _unscaled_vertical_metric(
                session, next(iter(products.values()))[0]
            )
        return products

    prepared = prepare_fontmake_sources(session.font_config, context, process_executor)
    compile_fontmake_formats(
        prepared,
        execution.base_formats,
        target_styles=session.target_styles,
        worker_budget=session.font_config.pool_size,
    )
    for fmt, paths in products.items():
        require_existing_files(paths, f"gftools {fmt}")
    if session.font_config.cache and not session.font_config.cleanup:
        session.cache.save_compilation(products)
    return products


def _unscaled_vertical_metric(
    session: BuildSession,
    fallback_font: Path | None = None,
) -> tuple[int, int]:
    """Return the unscaled source vertical metric when line_height != 1.

    Raw and base fonts already have line_height baked into their hhea tables,
    so reading hhea from them during cache reuse would scale line_height twice.
    """
    src_dir = Path(session.runtime_context.src_dir)
    designspace_path = src_dir / "MapleMono.designspace"
    if designspace_path.is_file():
        from fontTools.designspaceLib import DesignSpaceDocument
        from ufoLib2 import Font as UfoFont

        from scripts.font_ops.designspace import _resolve_default_source_vertical_metric

        document = DesignSpaceDocument.fromfile(designspace_path)
        default_source = document.findDefault()
        if default_source is not None:
            ufo_path = (
                Path(default_source.path)
                if default_source.path is not None
                else (
                    src_dir / default_source.filename
                    if default_source.filename
                    else None
                )
            )
            if ufo_path is not None and ufo_path.is_dir():
                with UfoFont.open(ufo_path) as ufo:
                    default_source.font = ufo
                    return _resolve_default_source_vertical_metric(default_source)
    if fallback_font is not None and session.font_config.line_height == 1:
        return read_font_vertical_metric(fallback_font)
    return session.runtime_context.resolved_vertical_metric


def _reuse_metrics(session: BuildSession, execution: ExecutionPlan) -> None:
    if session.font_config.line_height != 1:
        execution.context.resolved_vertical_metric = _unscaled_vertical_metric(session)
        return
    context = execution.context
    candidate_paths = [
        path
        for stage in ("variable", "ttf", "otf", "ttf-autohint")
        if stage in execution.reused
        for path in session.base_paths(stage, context)
    ]
    for candidate in candidate_paths:
        if candidate.is_file():
            context.resolved_vertical_metric = read_font_vertical_metric(candidate)
            logger.debug("Reuse cached base font outputs from %s", candidate)
            return
    logger.debug("Reuse cached downstream outputs without materialized base fonts")
