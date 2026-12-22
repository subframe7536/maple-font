from __future__ import annotations

from dataclasses import replace
from itertools import groupby
from typing import TYPE_CHECKING

from scripts.pipeline.artifacts import prune_stale_outputs
from scripts.pipeline.cjk.static import build_cjk_extended_static_fonts_from_cache
from scripts.pipeline.cjk.variable import build_cjk_variable_profiles_for_entry
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)
from scripts.utils.process import is_ci

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.pipeline.session import BuildSession, ExecutionPlan


def build_cjk_stage(
    session: BuildSession, execution: ExecutionPlan, process_executor: Executor
) -> None:
    context = execution.context
    if not session.plan.cjk_mode:
        if is_ci():
            set_log_task("cjk")
            logger.debug("Skip CJK outputs because no locale is selected")
        else:
            log_task(
                TaskName.CJK,
                "Skip CJK outputs: reason=no CJK locale selected",
            )
        return

    # BuildPlan emits each locale's NF and plain profiles together.
    targets = session.plan.cjk_targets
    for entry, stages in groupby(targets, key=lambda stage: targets[stage].entry):
        profiles = [(stage, targets[stage].output_locale) for stage in stages]
        output_locales = [locale for _, locale in profiles]
        task_message = (
            "Build CJK variable outputs (%s)"
            if session.plan.cjk_mode == "variable"
            else "Build CJK static outputs (%s)"
        )
        started_at = log_task(
            TaskName.CJK,
            task_message,
            ", ".join(output_locales),
            task_label=entry.locale_name.lower(),
            force_separator=True,
        )
        missing_profiles: list[tuple[str, str]] = []
        reused_count = 0
        for stage, output_locale in profiles:
            if stage in execution.reused:
                logger.info(
                    "Reuse cached CJK %s outputs (%s)",
                    session.plan.cjk_mode,
                    output_locale,
                )
                paths = session.cache.completed_paths(stage)
                if paths:
                    prune_stale_outputs(paths[0].parent, paths, pattern="*.ttf")
                reused_count += len(paths)
                continue
            missing_profiles.append((stage, output_locale))

        if not missing_profiles:
            log_task_complete(started_at, f"{reused_count} fonts")
            continue

        scoped_config = replace(
            session.font_config, cjk=replace(session.font_config.cjk, entries=[entry])
        )
        output_locale_set = {locale for _, locale in missing_profiles}
        if session.plan.cjk_mode == "variable":
            built = len(
                build_cjk_variable_profiles_for_entry(
                    entry,
                    scoped_config,
                    context,
                    process_executor,
                    output_locale_set,
                    session.cache,
                )
            )
        else:
            built = build_cjk_extended_static_fonts_from_cache(
                entry,
                scoped_config,
                context,
                session.target_styles,
                process_executor,
                output_locale_set,
                session.cache,
            )
        log_task_complete(started_at, f"{built} fonts")

        output_error: FileNotFoundError | None = None
        for stage, output_locale in missing_profiles:
            try:
                paths = session.cjk_paths(output_locale)
                session.cache.mark_stage_rebuilt(stage, paths)
                prune_stale_outputs(paths[0].parent, paths, pattern="*.ttf")
            except FileNotFoundError as error:  # noqa: PERF203
                if output_error is None:
                    output_error = error
        if output_error is not None:
            raise output_error
    context.is_cjk_built = bool(targets)
