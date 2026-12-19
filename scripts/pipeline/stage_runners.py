from __future__ import annotations

import shutil
from copy import deepcopy
from dataclasses import replace
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.metrics import read_font_vertical_metric
from scripts.pipeline.base import build_static_fonts, build_variable_fonts
from scripts.pipeline.cache.identity import compilation_identity
from scripts.pipeline.cache.instances import InstanceCache
from scripts.pipeline.cjk.static import build_cjk_extended_static_outputs
from scripts.pipeline.cjk.variable import build_cjk_extended_variable_outputs
from scripts.pipeline.compile import (
    compile_fontmake_formats,
    resolve_config_compiler_route,
)
from scripts.pipeline.derived import build_base_fonts, build_woff2_fonts
from scripts.pipeline.nerd_fonts import (
    build_nerd_font_variable_fonts,
    build_nerd_fonts,
    should_use_font_patcher,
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
    set_log_task,
)
from scripts.utils.process import is_ci

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedCJKBuildEntry
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.orchestrator import MapleBuildPipeline
    from scripts.pipeline.plan import BaseCompileFormat


def _prune_stale_outputs(output_dir: Path, kept_paths: list[Path]) -> None:
    """Remove stale files from a rebuilt stage directory that are not in kept_paths."""
    if not output_dir.is_dir():
        return
    kept = {path.resolve() for path in kept_paths}
    for candidate in output_dir.iterdir():
        if candidate.is_file() and candidate.resolve() not in kept:
            candidate.unlink()


def prepare_execution_plan(
    pipeline: MapleBuildPipeline,
) -> tuple[
    tuple[BaseCompileFormat, ...],
    bool,
    BuildRuntimeContext,
    dict[str, bool],
]:
    reused_stages: dict[str, bool] = {}
    pending: set[str] = set()
    private: set[str] = set()
    requested = pipeline._requested_cache_stages()
    internal_root = Path(pipeline.runtime_context.output_dir) / "temp" / "internal"

    def visit(stage: str) -> None:
        if stage in reused_stages:
            return
        if stage in {"ttf", "ttf-autohint", "variable"} and stage not in requested:
            private.add(stage)
            paths = [
                internal_root / path.parent.name / path.name
                for path in pipeline._base_stage_expected_paths(stage)
            ]
            hit = pipeline._cache_tracker.restore_internal(stage, paths)
        else:
            if stage in {"variable", "ttf", "otf", "ttf-autohint", "woff2"}:
                hit = pipeline._validate_cached_stage(
                    stage, pipeline._base_stage_expected_paths(stage)
                )
            else:
                hit = pipeline._validate_recorded_stage(stage)
            if not hit and stage in {"ttf", "ttf-autohint", "variable"}:
                paths = pipeline._base_stage_expected_paths(stage)
                if pipeline._cache_tracker.restore_internal(stage, paths):
                    hit = True
                    pipeline._mark_stage_rebuilt(stage, paths)
        if hit and stage in {"variable", "ttf", "otf", "ttf-autohint"}:
            pipeline._reused_bases.add(stage)
        reused_stages[stage] = hit
        if not hit:
            pending.add(stage)
            pipeline._invalidate_recorded_stage(stage)
            for dependency in pipeline.plan.dependencies(pipeline.font_config, stage):
                visit(dependency)

    for target in requested:
        visit(target)
    base_formats = tuple(
        fmt for fmt in pipeline.plan.required_base_formats if fmt in pending
    )
    need_autohint = "ttf-autohint" in pending

    stage_runtime_context = replace(
        pipeline.runtime_context,
        output_variable=(
            str(internal_root / "Variable")
            if "variable" in private
            else pipeline.runtime_context.output_variable
        ),
        output_ttf=(
            str(internal_root / "TTF")
            if "ttf" in private
            else pipeline.runtime_context.output_ttf
        ),
        output_ttf_hinted=(
            str(internal_root / "TTF-AutoHint")
            if "ttf-autohint" in private
            else pipeline.runtime_context.output_ttf_hinted
        ),
    )
    stage_runtime_context.ttf_base_dir = (
        stage_runtime_context.output_ttf_hinted
        if pipeline.font_config.use_hinted
        else stage_runtime_context.output_ttf
    )
    return base_formats, need_autohint, stage_runtime_context, reused_stages


def build_base_stage(
    pipeline: MapleBuildPipeline,
    base_formats: tuple[BaseCompileFormat, ...],
    process_executor: Executor,
    *,
    stage_runtime_context: BuildRuntimeContext | None = None,
) -> None:
    context = stage_runtime_context or pipeline.runtime_context
    if not base_formats:
        for stage, out_dir, exposed in (
            ("variable", context.output_variable, pipeline.plan.expose_variable),
            ("ttf", context.output_ttf, pipeline.plan.expose_ttf),
            ("otf", context.output_otf, pipeline.plan.expose_otf),
        ):
            if exposed and stage in pipeline._reused_bases:
                _prune_stale_outputs(
                    Path(out_dir),
                    pipeline._base_stage_expected_paths(stage, context),
                )
        pipeline.reuse_base_output_cache(context)
        return

    if "variable" in base_formats:
        makedirs(context.output_variable, exist_ok=True)
    if "ttf" in base_formats:
        makedirs(context.output_ttf, exist_ok=True)
    if "otf" in base_formats:
        makedirs(context.output_otf, exist_ok=True)

    temp_path = Path(context.output_dir) / "temp" / "fontmake"
    raw_dirs: dict[BaseCompileFormat, tuple[Path, str]] = {
        "variable": (temp_path / "variable", "*.ttf"),
        "ttf": (temp_path / "ttf", "*.ttf"),
        "otf": (temp_path / "otf", "*.otf"),
    }
    try:
        cached_raw_formats: list[BaseCompileFormat] = []
        formats_to_compile: list[BaseCompileFormat] = []
        for build_format in base_formats:
            raw_dir, _pattern = raw_dirs[build_format]
            required_styles = (
                None if build_format == "variable" else pipeline.target_styles
            )
            if pipeline._cache_tracker.restore_internal_dir(
                f"raw-{build_format}",
                raw_dir,
                required_styles=required_styles,
            ):
                logger.info("Reuse cached raw %s outputs", build_format.upper())
                cached_raw_formats.append(build_format)
            else:
                formats_to_compile.append(build_format)

        if formats_to_compile:
            fontmake_context = prepare_fontmake_sources(
                pipeline.font_config,
                context,
                process_executor,
            )
            target_raw_dirs: dict[BaseCompileFormat, tuple[Path, str]] = {
                "variable": (fontmake_context.raw_variable_dir, "*.ttf"),
                "ttf": (fontmake_context.raw_ttf_dir, "*.ttf"),
                "otf": (fontmake_context.raw_otf_dir, "*.otf"),
            }
            for build_format in cached_raw_formats:
                raw_dir, _pattern = target_raw_dirs[build_format]
                required_styles = (
                    None if build_format == "variable" else pipeline.target_styles
                )
                pipeline._cache_tracker.restore_internal_dir(
                    f"raw-{build_format}",
                    raw_dir,
                    required_styles=required_styles,
                )
            raw_dirs = target_raw_dirs
        else:
            fontmake_context = FontmakeBuildContext(
                temp_path=temp_path,
                raw_variable_dir=raw_dirs["variable"][0],
                raw_ttf_dir=raw_dirs["ttf"][0],
                raw_otf_dir=raw_dirs["otf"][0],
                sources=(
                    PreparedFontmakeSource("regular", "", (0, 0)),
                    PreparedFontmakeSource("italic", "", (0, 0)),
                ),
            )
            if pipeline.font_config.line_height != 1:
                for build_format in base_formats:
                    raw_dir, pattern = raw_dirs[build_format]
                    candidate = next(iter(sorted(raw_dir.glob(pattern))), None)
                    if candidate is not None:
                        context.resolved_vertical_metric = read_font_vertical_metric(
                            candidate
                        )
                        break

        format_labels = ", ".join(
            "Variable" if item == "variable" else item.upper() for item in base_formats
        )
        started_at = log_task(TaskName.GFTOOLS, "Build %s", format_labels)
        if formats_to_compile:
            instance_cache = None
            if (
                pipeline.should_use_cache
                and not pipeline.font_config.cleanup
                and not pipeline.font_config.googlefonts
                and any(fmt != "variable" for fmt in formats_to_compile)
            ):
                instance_cache = InstanceCache(
                    pipeline._cache_tracker.internal_root("instances"),
                    compilation_identity(
                        pipeline._cache_tracker.current_build_identity(), instances=True
                    ),
                )
            compiler_route = compile_fontmake_formats(
                fontmake_context,
                tuple(formats_to_compile),
                process_executor,
                target_styles=pipeline.target_styles,
                production_names=pipeline.plan.cjk_mode != "static",
                worker_budget=pipeline.font_config.pool_size,
                compiler_route=resolve_config_compiler_route(pipeline.font_config),
                instance_cache=instance_cache,
            )
            logger.info("Compiler route: %s", compiler_route)
            if pipeline.should_use_cache and not pipeline.font_config.cleanup:
                for build_format in formats_to_compile:
                    raw_dir, pattern = raw_dirs[build_format]
                    pipeline._cache_tracker.save_internal_dir(
                        f"raw-{build_format}", raw_dir, pattern
                    )
        else:
            logger.info("Skip gftools compile: using cached raw outputs")
        output_counts: list[tuple[str, int]] = []
        if "variable" in base_formats:
            variable_paths = build_variable_fonts(
                pipeline.font_config,
                context,
                fontmake_context,
                process_executor,
            )
            expected_var_paths = pipeline._base_stage_expected_paths(
                "variable", context
            )
            _prune_stale_outputs(Path(context.output_variable), expected_var_paths)
            if pipeline.plan.expose_variable:
                pipeline._mark_stage_rebuilt("variable", expected_var_paths)
            output_counts.append(("Variable", len(variable_paths or ())))
        for build_format in ("ttf", "otf"):
            if build_format in base_formats:
                static_paths = build_static_fonts(
                    pipeline.font_config,
                    context,
                    fontmake_context,
                    build_format,
                    pipeline.target_styles,
                    process_executor,
                )
                expected_static_paths = pipeline._base_stage_expected_paths(
                    build_format, context
                )
                out_dir = (
                    context.output_ttf if build_format == "ttf" else context.output_otf
                )
                _prune_stale_outputs(Path(out_dir), expected_static_paths)
                if (build_format == "ttf" and pipeline.plan.expose_ttf) or (
                    build_format == "otf" and pipeline.plan.expose_otf
                ):
                    pipeline._mark_stage_rebuilt(build_format, expected_static_paths)
                output_counts.append((build_format.upper(), len(static_paths or ())))
        summary = ", ".join(f"{label}: {count}" for label, count in output_counts)
        log_task_complete(started_at, summary)
    finally:
        shutil.rmtree(temp_path, ignore_errors=True)


def build_derived_stage(
    pipeline: MapleBuildPipeline,
    base_formats: tuple[BaseCompileFormat, ...],
    process_executor: Executor,
    *,
    stage_runtime_context: BuildRuntimeContext | None = None,
    build_autohint: bool | None = None,
    reused_stages: dict[str, bool] | None = None,
) -> None:
    context = stage_runtime_context or pipeline.runtime_context
    ttf_paths = pipeline._base_stage_expected_paths("ttf", context)
    hinted_paths = pipeline._base_stage_expected_paths("ttf-autohint", context)

    should_run_autohint = (
        build_autohint
        if build_autohint is not None
        else pipeline.plan.build_autohint
        and (
            "ttf" in base_formats
            or not pipeline.should_use_cache
            or not pipeline._validate_cached_stage(
                "ttf-autohint",
                pipeline._base_stage_expected_paths("ttf-autohint"),
            )
        )
    )
    if should_run_autohint:
        pipeline._invalidate_recorded_stage("ttf-autohint")
        makedirs(context.output_ttf_hinted, exist_ok=True)
        hinted_paths = build_base_fonts(
            pipeline.font_config,
            context,
            ttf_paths,
            process_executor,
        )
        expected_hinted_paths = pipeline._base_stage_expected_paths(
            "ttf-autohint", context
        )
        _prune_stale_outputs(Path(context.output_ttf_hinted), expected_hinted_paths)
        if pipeline.plan.expose_ttf_autohint:
            pipeline._mark_stage_rebuilt("ttf-autohint", expected_hinted_paths)
    elif reused_stages is not None and reused_stages.get("ttf-autohint", False):
        if pipeline.plan.expose_ttf_autohint:
            _prune_stale_outputs(
                Path(context.output_ttf_hinted),
                pipeline._base_stage_expected_paths("ttf-autohint", context),
            )
        logger.info("Reuse cached TTF-AutoHint outputs")
        logger.debug(
            "Cached TTF-AutoHint output path: %s",
            pipeline.runtime_context.output_ttf_hinted,
        )

    if pipeline.plan.build_woff2:
        should_run_woff2 = (
            not reused_stages.get("woff2", False)
            if reused_stages is not None
            else (
                "ttf" in base_formats
                or not pipeline.should_use_cache
                or not pipeline._validate_cached_stage(
                    "woff2",
                    pipeline._base_stage_expected_paths("woff2"),
                )
            )
        )
        if should_run_woff2:
            pipeline._invalidate_recorded_stage("woff2")
            build_woff2_fonts(
                ttf_paths,
                context,
                process_executor,
            )
            expected_woff2_paths = pipeline._base_stage_expected_paths("woff2", context)
            _prune_stale_outputs(Path(context.output_woff2), expected_woff2_paths)
            pipeline._mark_stage_rebuilt("woff2", expected_woff2_paths)
        else:
            _prune_stale_outputs(
                Path(context.output_woff2),
                pipeline._base_stage_expected_paths("woff2", context),
            )
            logger.info("Reuse cached WOFF2 outputs")
            logger.debug(
                "Cached WOFF2 output path: %s",
                pipeline.runtime_context.output_woff2,
            )
    elif pipeline.font_config.wants_format("woff2") and pipeline.font_config.debug:
        set_log_task("woff2")
        logger.debug("Skip WOFF2 conversion for a debug build")

    if pipeline.plan.build_nerd_font:
        can_reuse_nf = (
            reused_stages.get("nf", False)
            if reused_stages is not None
            else pipeline._validate_recorded_stage("nf")
        )
        if can_reuse_nf:
            _prune_stale_outputs(
                Path(context.output_nf),
                pipeline._nf_stage_expected_paths(),
            )
            logger.info("Reuse cached NF outputs")
            context.is_nf_built = True
        else:
            pipeline._invalidate_recorded_stage("nf")
            nf_inputs = hinted_paths if pipeline.font_config.use_hinted else ttf_paths
            build_nerd_fonts(
                pipeline.font_config,
                context,
                nf_inputs,
                process_executor,
            )
            expected_nf_paths = pipeline._nf_stage_expected_paths()
            _prune_stale_outputs(Path(context.output_nf), expected_nf_paths)
            pipeline._mark_stage_rebuilt("nf", expected_nf_paths)
    else:
        set_log_task("nerd-font")
        logger.debug("Skip Nerd Font outputs because the stage is disabled")

    if pipeline.plan.build_nerd_font_variable:
        can_reuse_nf_var = (
            reused_stages.get("nf-variable", False)
            if reused_stages is not None
            else pipeline._validate_recorded_stage("nf-variable")
        )
        if can_reuse_nf_var:
            _prune_stale_outputs(
                Path(context.output_nf_variable),
                pipeline._nf_variable_stage_expected_paths(),
            )
            logger.info("Reuse cached variable NF outputs")
        else:
            pipeline._invalidate_recorded_stage("nf-variable")
            variable_paths = pipeline._base_stage_expected_paths("variable", context)
            static_source_paths = (
                hinted_paths if pipeline.font_config.use_hinted else ttf_paths
            )
            build_nerd_font_variable_fonts(
                pipeline.font_config,
                context,
                variable_paths,
                [
                    path
                    for style in ("Regular", "Italic")
                    for path in static_source_paths
                    if path.stem.endswith(f"-{style}")
                ]
                if should_use_font_patcher(pipeline.font_config)
                else None,
                process_executor,
            )
            expected_nf_var_paths = pipeline._nf_variable_stage_expected_paths()
            _prune_stale_outputs(
                Path(context.output_nf_variable), expected_nf_var_paths
            )
            pipeline._mark_stage_rebuilt("nf-variable", expected_nf_var_paths)
        context.is_nf_built = True
    else:
        set_log_task("nerd-font")
        logger.debug("Skip variable Nerd Font outputs because the stage is disabled")


def build_cjk_stage(
    pipeline: MapleBuildPipeline,
    process_executor: Executor,
    *,
    stage_runtime_context: BuildRuntimeContext | None = None,
    reused_stages: dict[str, bool] | None = None,
) -> None:
    context = stage_runtime_context or pipeline.runtime_context
    if not pipeline.plan.cjk_mode:
        if is_ci():
            set_log_task("cjk")
            logger.debug("Skip CJK outputs because no locale is selected")
        else:
            log_task(
                TaskName.CJK,
                "Skip CJK outputs: reason=no CJK locale selected",
            )
        return

    built_any = False
    stage_groups: list[tuple[ResolvedCJKBuildEntry, list[tuple[str, str]]]] = []
    for stage, entry, output_locale in pipeline._cjk_stage_targets():
        for grouped_entry, profiles in stage_groups:
            if grouped_entry is entry:
                profiles.append((stage, output_locale))
                break
        else:
            stage_groups.append((entry, [(stage, output_locale)]))

    for entry, profiles in stage_groups:
        output_locales = [output_locale for _stage, output_locale in profiles]
        task_message = (
            "Build CJK variable outputs (%s)"
            if pipeline.plan.cjk_mode == "variable"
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
            can_reuse = (
                reused_stages.get(stage, False)
                if reused_stages is not None
                else pipeline._validate_recorded_stage(stage)
            )
            if can_reuse:
                logger.info(
                    "Reuse cached CJK %s outputs (%s)",
                    pipeline.plan.cjk_mode,
                    output_locale,
                )
                reused_count += len(pipeline._cjk_stage_paths(output_locale))
                built_any = True
                continue
            pipeline._invalidate_recorded_stage(stage)
            missing_profiles.append((stage, output_locale))

        if not missing_profiles:
            log_task_complete(started_at, f"{reused_count} fonts")
            continue

        missing_locales = [output_locale for _stage, output_locale in missing_profiles]
        scoped_config = deepcopy(pipeline.font_config)
        scoped_config.cjk.entries = [entry]
        output_locale_set = set(missing_locales)
        if pipeline.plan.cjk_mode == "variable":
            build_cjk_extended_variable_outputs(
                scoped_config,
                context,
                process_executor,
                output_locale_set,
                started_at=started_at,
                cache=pipeline._cache_tracker,
            )
        else:
            build_cjk_extended_static_outputs(
                scoped_config,
                context,
                pipeline.target_styles,
                process_executor,
                output_locale_set,
                started_at=started_at,
                cache=pipeline._cache_tracker,
            )

        output_error: FileNotFoundError | None = None
        for stage, output_locale in missing_profiles:
            try:
                pipeline._mark_stage_rebuilt(
                    stage,
                    pipeline._cjk_stage_expected_paths(output_locale),
                )
            except FileNotFoundError as error:  # noqa: PERF203
                if output_error is None:
                    output_error = error
        if output_error is not None:
            raise output_error
        built_any = True
    context.is_cjk_built = built_any
