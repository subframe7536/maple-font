from __future__ import annotations

import shutil
from concurrent.futures import Future, as_completed, wait
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.metrics import read_font_vertical_metric
from scripts.pipeline.artifacts import is_target_style_file, prune_stale_outputs
from scripts.pipeline.base import (
    StaticPostprocessJob,
    VariablePostprocessJob,
    postprocess_static_font_job,
    postprocess_variable_font_job,
)
from scripts.pipeline.cache.identity import compilation_identity
from scripts.pipeline.cache.instances import InstanceCache
from scripts.pipeline.compile import (
    compile_fontmake_formats,
    resolve_config_compiler_route,
)
from scripts.pipeline.sources import (
    FontmakeBuildContext,
    PreparedFontmakeSource,
    prepare_fontmake_sources,
)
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
        fontmake_context = _prepare_raw_fonts(
            session, execution, process_executor, temp_path
        )
        # Submit all independent base postprocessing jobs together so variable,
        # TTF, and OTF share the executor without sequential barriers.
        futures_by_format: dict[BaseCompileFormat, list[Future[Path]]] = {}
        all_futures: list[Future[Path]] = []
        for fmt in base_formats:
            fmt_futures: list[Future[Path]] = []
            if fmt == "variable":
                for source in fontmake_context.sources:
                    job = VariablePostprocessJob(
                        raw_path=str(
                            fontmake_context.raw_variable_dir / f"{source.style}.ttf"
                        ),
                        style=source.style,
                        font_config=session.font_config,
                        runtime_context=context,
                    )
                    fmt_futures.append(
                        process_executor.submit(postprocess_variable_font_job, job)
                    )
            else:
                raw_dir = (
                    fontmake_context.raw_ttf_dir
                    if fmt == "ttf"
                    else fontmake_context.raw_otf_dir
                )
                for font_path in sorted(raw_dir.glob(f"*.{fmt}")):
                    if not is_target_style_file(font_path.name, session.target_styles):
                        continue
                    job = StaticPostprocessJob(
                        input_path=str(font_path),
                        output_dir=str(directories[fmt]),
                        font_config=session.font_config,
                        runtime_context=context,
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
            if fmt in session.requested_stages:
                session.cache.mark_stage_rebuilt(fmt, expected)
            summary.append(f"{labels[fmt]}: {len(built)}")
        log_task_complete(started_at, ", ".join(summary))
    finally:
        shutil.rmtree(temp_path, ignore_errors=True)


def _prepare_raw_fonts(
    session: BuildSession,
    execution: ExecutionPlan,
    process_executor: Executor,
    temp_path: Path,
) -> FontmakeBuildContext:
    """Resolve raw hits before preparing sources, then restore each hit once."""
    context = execution.context
    cached = {fmt: session.cache.raw_paths(fmt) for fmt in execution.base_formats}
    formats_to_compile = tuple(fmt for fmt, paths in cached.items() if not paths)
    if formats_to_compile:
        fontmake_context = prepare_fontmake_sources(
            session.font_config, context, process_executor
        )
    else:
        shutil.rmtree(temp_path, ignore_errors=True)
        fontmake_context = FontmakeBuildContext(
            temp_path,
            temp_path / "variable",
            temp_path / "ttf",
            temp_path / "otf",
            sources=(
                PreparedFontmakeSource("regular", "", (0, 0)),
                PreparedFontmakeSource("italic", "", (0, 0)),
            ),
        )
        if session.font_config.line_height != 1 or session.plan.cjk_mode:
            context.resolved_vertical_metric = _unscaled_vertical_metric(
                session, cached[execution.base_formats[0]][0]
            )

    raw_dirs: dict[BaseCompileFormat, tuple[Path, str]] = {
        "variable": (fontmake_context.raw_variable_dir, "*.ttf"),
        "ttf": (fontmake_context.raw_ttf_dir, "*.ttf"),
        "otf": (fontmake_context.raw_otf_dir, "*.otf"),
    }
    for fmt, paths in cached.items():
        if paths:
            logger.info("Reuse cached raw %s outputs", fmt.upper())
            directory, _ = raw_dirs[fmt]
            directory.mkdir(parents=True, exist_ok=True)
            for path in paths:
                shutil.copyfile(path, directory / path.name)
    if formats_to_compile:
        instance_cache = None
        if (
            session.font_config.cache
            and not session.font_config.cleanup
            and not session.font_config.googlefonts
            and any(fmt != "variable" for fmt in formats_to_compile)
        ):
            instance_cache = InstanceCache(
                session.cache.internal_root("instances"),
                compilation_identity(
                    session.cache.current_build_identity(), instances=True
                ),
            )
        compiler_route = compile_fontmake_formats(
            fontmake_context,
            formats_to_compile,
            process_executor,
            target_styles=session.target_styles,
            production_names=True,
            worker_budget=session.font_config.pool_size,
            compiler_route=resolve_config_compiler_route(session.font_config),
            instance_cache=instance_cache,
        )
        logger.info("Compiler route: %s", compiler_route)
        if session.font_config.cache and not session.font_config.cleanup:
            for build_format in formats_to_compile:
                raw_dir, pattern = raw_dirs[build_format]
                session.cache.save_internal_dir(f"raw-{build_format}", raw_dir, pattern)
    else:
        logger.info("Skip gftools compile: using cached raw outputs")
    return fontmake_context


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
                default_source.font = UfoFont.open(ufo_path)
                try:
                    return _resolve_default_source_vertical_metric(default_source)
                finally:
                    default_source.font = None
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
