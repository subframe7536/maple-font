from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.artifacts import prune_stale_outputs
from scripts.pipeline.derived import build_base_fonts as build_hinted_fonts
from scripts.pipeline.derived import build_woff2_fonts
from scripts.pipeline.nerd_fonts import (
    build_nerd_font_variable_fonts,
    build_nerd_fonts,
    should_use_font_patcher,
)
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.pipeline.session import BuildSession, ExecutionPlan


def build_derived_stage(
    session: BuildSession, execution: ExecutionPlan, process_executor: Executor
) -> None:
    context = execution.context
    ttf_paths = session.base_paths("ttf", context)
    hinted_paths = session.base_paths("ttf-autohint", context)
    needs_nf = session.plan.build_nerd_font or session.plan.build_nerd_font_variable
    nf_needs_hinted = (
        needs_nf
        and session.font_config.use_hinted
        and session.font_config.needs_nerd_font_static_base()
    )

    def run_autohint() -> None:
        if execution.build_autohint:
            directory = Path(context.output_ttf_hinted)
            directory.mkdir(parents=True, exist_ok=True)
            build_hinted_fonts(
                session.font_config, context, ttf_paths, process_executor
            )
            prune_stale_outputs(directory, hinted_paths)
            if session.plan.expose_ttf_autohint:
                session.cache.mark_stage_rebuilt("ttf-autohint", hinted_paths)
        elif "ttf-autohint" in execution.reused:
            if session.plan.expose_ttf_autohint:
                prune_stale_outputs(Path(context.output_ttf_hinted), hinted_paths)
            logger.info("Reuse cached TTF-AutoHint outputs")

    # WOFF2 always consumes plain TTF, even when Nerd Font uses hinted TTF.
    def run_woff2() -> None:
        if session.plan.build_woff2:
            paths = session.base_paths("woff2", context)
            if "woff2" in execution.reused:
                logger.info("Reuse cached WOFF2 outputs")
            else:
                build_woff2_fonts(ttf_paths, context, process_executor)
                session.cache.mark_stage_rebuilt("woff2", paths)
            prune_stale_outputs(Path(context.output_woff2), paths)
        elif session.font_config.wants_format("woff2") and session.font_config.debug:
            set_log_task("woff2")
            logger.debug("Skip WOFF2 conversion for a debug build")

    def run_nf() -> None:
        static_paths = hinted_paths if session.font_config.use_hinted else ttf_paths
        _build_nerd_font(session, execution, static_paths, process_executor)

    def run_autohint_then_nf() -> None:
        run_autohint()
        if nf_needs_hinted:
            run_nf()

    # Run independent derived pipelines concurrently on the shared executor.
    tasks = [run_autohint_then_nf]
    if session.plan.build_woff2 and "woff2" not in execution.reused:
        tasks.append(run_woff2)
    else:
        run_woff2()
    if needs_nf and not nf_needs_hinted:
        tasks.append(run_nf)

    if session.font_config.pool_size <= 1 or len(tasks) == 1:
        for task in tasks:
            task()
    else:
        with ThreadPoolExecutor(max_workers=len(tasks)) as coordinator:
            futures = [coordinator.submit(task) for task in tasks]
            for future in futures:
                future.result()


def _build_nerd_font(
    session: BuildSession,
    execution: ExecutionPlan,
    static_paths: list[Path],
    executor: Executor,
) -> None:
    context = execution.context
    config = session.font_config
    variable = session.plan.build_nerd_font_variable
    stage = "nf-variable" if variable else "nf"
    outputs = session.nf_variable_paths() if variable else session.nf_paths()
    directory = context.output_nf_variable if variable else context.output_nf

    if stage in execution.reused:
        logger.info("Reuse cached %s outputs", "variable NF" if variable else "NF")
    else:
        if variable:
            patcher_sources = None
            if should_use_font_patcher(config):
                patcher_sources = [
                    path
                    for style in ("Regular", "Italic")
                    for path in static_paths
                    if path.stem.endswith(f"-{style}")
                ]
            build_nerd_font_variable_fonts(
                config,
                context,
                session.base_paths("variable", context),
                patcher_sources,
                executor,
            )
        else:
            build_nerd_fonts(config, context, static_paths, executor)
        session.cache.mark_stage_rebuilt(stage, outputs)
    prune_stale_outputs(Path(directory), outputs)
    context.is_nf_built = True
