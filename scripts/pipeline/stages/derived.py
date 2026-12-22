from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.artifacts import prune_stale_outputs
from scripts.pipeline.derived import build_hinted_fonts, build_woff2_fonts
from scripts.pipeline.nerd_fonts import (
    build_nerd_font_variable_fonts,
    build_nerd_fonts,
)
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.pipeline.session import BuildSession, ExecutionPlan


def build_derived_stage(
    session: BuildSession, execution: ExecutionPlan, process_executor: Executor
) -> None:
    """Run AutoHint, WOFF2 and Nerd Font in order on the shared executor.

    Each builder already spreads its own jobs over the executor. NF runs last
    because it may read the hinted TTFs that AutoHint produces.
    """
    _run_autohint(session, execution, process_executor)
    _run_woff2(session, execution, process_executor)
    plan = session.plan
    if plan.build_nerd_font or plan.build_nerd_font_variable:
        context = execution.context
        static_stage = "ttf-autohint" if session.font_config.use_hinted else "ttf"
        _build_nerd_font(
            session,
            execution,
            session.paths(static_stage, context),
            process_executor,
        )


def _run_autohint(
    session: BuildSession, execution: ExecutionPlan, process_executor: Executor
) -> None:
    context = execution.context
    hinted_paths = session.paths("ttf-autohint", context)
    if execution.build_autohint:
        directory = Path(context.output_ttf_hinted)
        directory.mkdir(parents=True, exist_ok=True)
        build_hinted_fonts(
            session.font_config,
            context,
            session.paths("ttf", context),
            process_executor,
        )
        prune_stale_outputs(directory, hinted_paths)
        session.cache.mark_stage_rebuilt("ttf-autohint", hinted_paths)
    elif "ttf-autohint" in execution.reused:
        if session.plan.expose_ttf_autohint:
            prune_stale_outputs(Path(context.output_ttf_hinted), hinted_paths)
        logger.info("Reuse cached TTF-AutoHint outputs")


def _run_woff2(
    session: BuildSession, execution: ExecutionPlan, process_executor: Executor
) -> None:
    # WOFF2 always consumes plain TTF, even when Nerd Font uses hinted TTF.
    context = execution.context
    if session.plan.build_woff2:
        paths = session.paths("woff2", context)
        if "woff2" in execution.reused:
            logger.info("Reuse cached WOFF2 outputs")
        else:
            build_woff2_fonts(session.paths("ttf", context), context, process_executor)
            session.cache.mark_stage_rebuilt("woff2", paths)
        prune_stale_outputs(Path(context.output_woff2), paths)
    elif session.font_config.wants_format("woff2") and session.font_config.debug:
        set_log_task("woff2")
        logger.debug("Skip WOFF2 conversion for a debug build")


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
    outputs = session.paths(stage)
    directory = context.output_nf_variable if variable else context.output_nf

    if stage in execution.reused:
        logger.info("Reuse cached %s outputs", "variable NF" if variable else "NF")
    else:
        if variable:
            patcher_sources = None
            if config.nerd_font.uses_font_patcher():
                patcher_sources = [
                    path
                    for style in ("Regular", "Italic")
                    for path in static_paths
                    if path.stem.endswith(f"-{style}")
                ]
            build_nerd_font_variable_fonts(
                config,
                context,
                session.paths("variable", context),
                patcher_sources,
                executor,
            )
        else:
            build_nerd_fonts(config, context, static_paths, executor)
        session.cache.mark_stage_rebuilt(stage, outputs)
    prune_stale_outputs(Path(directory), outputs)
    context.is_nf_built = True
