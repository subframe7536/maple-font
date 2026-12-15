#!/usr/bin/env python3
from __future__ import annotations

import json
import shutil
import time
from copy import deepcopy
from dataclasses import replace
from os import environ, makedirs
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.config.resolver import BuildConfigResolver
from scripts.config.runtime import BuildRuntimeContext
from scripts.font_ops.metrics import read_font_vertical_metric
from scripts.pipeline.artifacts import (
    IGNORED_OUTPUT_DIRS,
    cleanup_unselected_base_formats,
    ensure_base_output_dirs,
    expected_base_stage_paths,
    expected_cjk_stage_paths,
    expected_nf_stage_paths,
    expected_nf_variable_stage_paths,
)
from scripts.pipeline.base import build_static_fonts, build_variable_fonts
from scripts.pipeline.cache import StageCacheTracker
from scripts.pipeline.cjk_outputs import (
    build_cjk_extended_static_outputs,
    build_cjk_extended_variable_outputs,
)
from scripts.pipeline.compile import compile_fontmake_formats
from scripts.pipeline.derived import build_base_fonts, build_woff2_fonts
from scripts.pipeline.nerd_fonts import (
    build_nerd_font_variable_fonts,
    build_nerd_fonts,
    should_use_font_patcher,
)
from scripts.pipeline.plan import BaseCompileFormat, BuildPlan
from scripts.pipeline.qa import run_googlefonts_qa
from scripts.pipeline.sources import prepare_fontmake_sources
from scripts.utils.errors import BuildDependencyError
from scripts.utils.files import archive_fonts, join_path, write_json
from scripts.utils.logging import (
    ENVIRONMENT_VARIABLE,
    TaskName,
    configure_logging,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)
from scripts.utils.process import (
    SynchronousExecutor,
    create_process_executor,
    is_ci,
)
from scripts.utils.version import version_tag

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig


class MapleBuildPipeline:
    """Coordinate the Maple Mono build pipeline without crossing process boundaries."""

    def __init__(
        self,
        font_config: ResolvedConfig,
        runtime_context: BuildRuntimeContext,
    ) -> None:
        self.font_config = font_config
        self.runtime_context = runtime_context
        self.should_use_cache = font_config.cache
        self.plan = BuildPlan.from_config(font_config)
        self.target_styles = self.plan.target_styles
        self.start_time = 0.0
        self._cache_tracker = StageCacheTracker(font_config, runtime_context, self.plan)

    def build(self) -> None:
        self.start_build_timer()
        self.prepare_output_root()
        self.write_build_config()

        process_executor = (
            SynchronousExecutor()
            if self.font_config.pool_size <= 1
            else create_process_executor(
                max_workers=self.font_config.pool_size,
                fallback_to_threads=True,
            )
        )
        try:
            with process_executor:
                (
                    base_formats,
                    build_autohint,
                    stage_runtime_context,
                    reused_stages,
                ) = self._prepare_execution_plan()
                self._build_base_outputs(
                    base_formats,
                    process_executor,
                    stage_runtime_context=stage_runtime_context,
                )
                ran_autohint, ran_nf = self._build_derived_outputs(
                    base_formats,
                    process_executor,
                    stage_runtime_context=stage_runtime_context,
                    build_autohint=build_autohint,
                    reused_stages=reused_stages,
                )
                self._build_cjk_outputs(
                    process_executor,
                    stage_runtime_context=stage_runtime_context,
                    reused_stages=reused_stages,
                    base_formats=base_formats,
                    ran_autohint=ran_autohint,
                    ran_nf=ran_nf,
                )
                self.runtime_context.resolved_vertical_metric = (
                    stage_runtime_context.resolved_vertical_metric
                )
                self.runtime_context.is_nf_built = stage_runtime_context.is_nf_built
                self.runtime_context.is_cjk_built = stage_runtime_context.is_cjk_built
        finally:
            shutil.rmtree(
                Path(self.runtime_context.output_dir) / "temp",
                ignore_errors=True,
            )

        if not self.should_use_cache and self.plan.cleanup_base_static:
            cleanup_unselected_base_formats(self.font_config, self.runtime_context)

        self.write_build_record()

        if self.plan.archive:
            self.archive_outputs()

        if self.font_config.qa:
            run_googlefonts_qa(self.font_config, self.runtime_context)

        self.finish_build()

    def _prepare_execution_plan(
        self,
    ) -> tuple[
        tuple[BaseCompileFormat, ...],
        bool,
        BuildRuntimeContext,
        dict[str, bool],
    ]:
        reused_stages: dict[str, bool] = {}
        cjk_targets = self._cjk_stage_targets()
        if self.should_use_cache:
            if self.plan.build_autohint:
                reused_stages["ttf-autohint"] = self._has_cached_hinted_ttf()
            if self.plan.build_woff2:
                reused_stages["woff2"] = self._validate_cached_stage(
                    "woff2", self._base_stage_expected_paths("woff2")
                )
            if self.plan.build_nerd_font:
                reused_stages["nf"] = self._validate_recorded_stage("nf")
            if self.plan.build_nerd_font_variable:
                reused_stages["nf-variable"] = self._validate_recorded_stage(
                    "nf-variable"
                )
            for stage, _entry, _locale in cjk_targets:
                reused_stages[stage] = self._validate_recorded_stage(stage)

        has_uncached_cjk = any(
            not reused_stages.get(stage, False)
            for stage, _entry, _locale in cjk_targets
        )
        need_variable = (
            self.plan.expose_variable
            or (
                self.plan.build_nerd_font_variable
                and not reused_stages.get("nf-variable", False)
            )
            or (self.plan.cjk_mode == "variable" and has_uncached_cjk)
        )
        need_static_downstream = (
            (self.plan.build_nerd_font and not reused_stages.get("nf", False))
            or (
                self.plan.build_nerd_font_variable
                and should_use_font_patcher(self.font_config)
                and not reused_stages.get("nf-variable", False)
            )
            or (self.plan.cjk_mode == "static" and has_uncached_cjk)
        )
        need_autohint = (
            self.plan.build_autohint
            and not reused_stages.get("ttf-autohint", False)
            and (
                self.plan.expose_ttf_autohint
                or (self.font_config.use_hinted and need_static_downstream)
            )
        )
        need_ttf = (
            self.plan.expose_ttf
            or need_autohint
            or (self.plan.build_woff2 and not reused_stages.get("woff2", False))
            or (not self.font_config.use_hinted and need_static_downstream)
        )

        needed_base_formats: list[BaseCompileFormat] = []
        if need_variable:
            needed_base_formats.append("variable")
        if need_ttf:
            needed_base_formats.append("ttf")
        if self.plan.expose_otf:
            needed_base_formats.append("otf")

        base_formats = self.base_formats_to_build(tuple(needed_base_formats))
        if need_autohint:
            self._invalidate_recorded_stage("ttf-autohint")

        internal_root = Path(self.runtime_context.output_dir) / "temp" / "internal"
        stage_runtime_context = replace(
            self.runtime_context,
            output_variable=(
                str(internal_root / "Variable")
                if "variable" in base_formats and not self.plan.expose_variable
                else self.runtime_context.output_variable
            ),
            output_ttf=(
                str(internal_root / "TTF")
                if "ttf" in base_formats and not self.plan.expose_ttf
                else self.runtime_context.output_ttf
            ),
            output_ttf_hinted=(
                str(internal_root / "TTF-AutoHint")
                if need_autohint and not self.plan.expose_ttf_autohint
                else self.runtime_context.output_ttf_hinted
            ),
        )
        return base_formats, need_autohint, stage_runtime_context, reused_stages

    def _build_base_outputs(
        self,
        base_formats: tuple[BaseCompileFormat, ...],
        process_executor: Executor,
        *,
        stage_runtime_context: BuildRuntimeContext | None = None,
    ) -> None:
        context = stage_runtime_context or self.runtime_context
        if not base_formats:
            self.reuse_base_output_cache(context)
            return

        if "variable" in base_formats:
            makedirs(context.output_variable, exist_ok=True)
        if "ttf" in base_formats:
            makedirs(context.output_ttf, exist_ok=True)
        if "otf" in base_formats:
            makedirs(context.output_otf, exist_ok=True)

        fontmake_context = prepare_fontmake_sources(
            self.font_config,
            context,
            process_executor,
        )
        try:
            format_labels = ", ".join(
                "Variable" if item == "variable" else item.upper()
                for item in base_formats
            )
            started_at = log_task(TaskName.FONTMAKE, "Build %s", format_labels)
            compile_fontmake_formats(
                fontmake_context,
                base_formats,
                process_executor,
                target_styles=self.target_styles,
                googlefonts=self.font_config.googlefonts,
            )
            output_counts: list[tuple[str, int]] = []
            if "variable" in base_formats:
                variable_paths = build_variable_fonts(
                    self.font_config,
                    context,
                    fontmake_context,
                    process_executor,
                )
                if self.plan.expose_variable:
                    self._mark_stage_rebuilt(
                        "variable",
                        self._base_stage_expected_paths("variable", context),
                    )
                output_counts.append(("Variable", len(variable_paths or ())))
            for build_format in ("ttf", "otf"):
                if build_format in base_formats:
                    static_paths = build_static_fonts(
                        self.font_config,
                        context,
                        fontmake_context,
                        build_format,
                        self.target_styles,
                        process_executor,
                    )
                    if (build_format == "ttf" and self.plan.expose_ttf) or (
                        build_format == "otf" and self.plan.expose_otf
                    ):
                        self._mark_stage_rebuilt(
                            build_format,
                            self._base_stage_expected_paths(build_format, context),
                        )
                    output_counts.append(
                        (build_format.upper(), len(static_paths or ()))
                    )
            summary = ", ".join(f"{label}: {count}" for label, count in output_counts)
            log_task_complete(started_at, summary)
        finally:
            shutil.rmtree(fontmake_context.temp_path, ignore_errors=True)

    def _build_derived_outputs(
        self,
        base_formats: tuple[BaseCompileFormat, ...],
        process_executor: Executor,
        *,
        stage_runtime_context: BuildRuntimeContext | None = None,
        build_autohint: bool | None = None,
        reused_stages: dict[str, bool] | None = None,
    ) -> tuple[bool, bool]:
        context = stage_runtime_context or self.runtime_context
        ttf_paths = self._base_stage_expected_paths("ttf", context)
        hinted_paths = self._base_stage_expected_paths("ttf-autohint", context)
        ran_autohint = False
        ran_nf = False

        should_run_autohint = (
            build_autohint or (self.plan.build_autohint and "ttf" in base_formats)
            if build_autohint is not None
            else self.should_build_hinted_ttf(base_formats)
        )
        if should_run_autohint:
            self._invalidate_recorded_stage("ttf-autohint")
            makedirs(context.output_ttf_hinted, exist_ok=True)
            hinted_paths = build_base_fonts(
                self.font_config,
                context,
                ttf_paths,
                process_executor,
            )
            ran_autohint = True
            if self.plan.expose_ttf_autohint:
                self._mark_stage_rebuilt(
                    "ttf-autohint",
                    self._base_stage_expected_paths("ttf-autohint", context),
                )
        elif reused_stages is not None and reused_stages.get("ttf-autohint", False):
            logger.info("Reuse cached TTF-AutoHint outputs")
            logger.debug(
                "Cached TTF-AutoHint output path: %s",
                self.runtime_context.output_ttf_hinted,
            )

        if self.plan.build_woff2:
            should_run_woff2 = (
                "ttf" in base_formats or not reused_stages.get("woff2", False)
                if reused_stages is not None
                else self.should_build_woff2_outputs(base_formats)
            )
            if should_run_woff2:
                self._invalidate_recorded_stage("woff2")
                build_woff2_fonts(
                    ttf_paths,
                    context,
                    process_executor,
                )
                self._mark_stage_rebuilt(
                    "woff2",
                    self._base_stage_expected_paths("woff2", context),
                )
            else:
                logger.info("Reuse cached WOFF2 outputs")
                logger.debug(
                    "Cached WOFF2 output path: %s",
                    self.runtime_context.output_woff2,
                )
        elif self.font_config.wants_format("woff2") and self.font_config.debug:
            set_log_task("woff2")
            logger.debug("Skip WOFF2 conversion for a debug build")

        if self.plan.build_nerd_font:
            can_reuse_nf = (
                reused_stages.get("nf", False)
                if reused_stages is not None
                else self._validate_recorded_stage("nf")
            )
            if can_reuse_nf and "ttf" not in base_formats and not ran_autohint:
                logger.info("Reuse cached NF outputs")
                context.is_nf_built = True
            else:
                self._invalidate_recorded_stage("nf")
                nf_inputs = hinted_paths if self.font_config.use_hinted else ttf_paths
                build_nerd_fonts(
                    self.font_config,
                    context,
                    nf_inputs,
                    process_executor,
                )
                self._mark_stage_rebuilt("nf", self._nf_stage_expected_paths())
                ran_nf = True
        else:
            set_log_task("nerd-font")
            logger.debug("Skip Nerd Font outputs because the stage is disabled")

        if self.plan.build_nerd_font_variable:
            can_reuse_nf_var = (
                reused_stages.get("nf-variable", False)
                if reused_stages is not None
                else self._validate_recorded_stage("nf-variable")
            )
            if (
                can_reuse_nf_var
                and "variable" not in base_formats
                and not (
                    should_use_font_patcher(self.font_config)
                    and ("ttf" in base_formats or ran_autohint)
                )
            ):
                logger.info("Reuse cached variable NF outputs")
            else:
                self._invalidate_recorded_stage("nf-variable")
                variable_paths = self._base_stage_expected_paths("variable", context)
                static_source_paths = (
                    hinted_paths if self.font_config.use_hinted else ttf_paths
                )
                build_nerd_font_variable_fonts(
                    self.font_config,
                    context,
                    variable_paths,
                    static_source_paths
                    if should_use_font_patcher(self.font_config)
                    else None,
                    process_executor,
                )
                self._mark_stage_rebuilt(
                    "nf-variable",
                    self._nf_variable_stage_expected_paths(),
                )
            context.is_nf_built = True
        else:
            set_log_task("nerd-font")
            logger.debug(
                "Skip variable Nerd Font outputs because the stage is disabled"
            )

        return ran_autohint, ran_nf

    def _cjk_stage_targets(
        self,
    ) -> list[tuple[str, ResolvedCJKBuildEntry, str]]:
        return self.plan.cjk_stage_targets(self.font_config)

    def _cjk_stage_expected_paths(self, output_locale: str) -> list[Path]:
        return expected_cjk_stage_paths(
            output_locale,
            self.plan.cjk_mode,
            self.font_config,
            self.runtime_context,
            self.target_styles,
        )

    def _cjk_stage_paths(self, output_locale: str) -> list[Path]:
        return [
            path
            for path in self._cjk_stage_expected_paths(output_locale)
            if path.is_file()
        ]

    def _build_cjk_outputs(
        self,
        process_executor: Executor,
        *,
        stage_runtime_context: BuildRuntimeContext | None = None,
        reused_stages: dict[str, bool] | None = None,
        base_formats: tuple[BaseCompileFormat, ...] = (),
        ran_autohint: bool = False,
        ran_nf: bool = False,
    ) -> None:
        context = stage_runtime_context or self.runtime_context
        if self.plan.cjk_mode:
            built_any = False
            upstream_rebuilt = (
                ("variable" in base_formats)
                if self.plan.cjk_mode == "variable"
                else ("ttf" in base_formats or ran_autohint or ran_nf)
            )
            stage_groups: list[tuple[ResolvedCJKBuildEntry, list[tuple[str, str]]]] = []
            for stage, entry, output_locale in self._cjk_stage_targets():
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
                    if self.plan.cjk_mode == "variable"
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
                    can_reuse = not upstream_rebuilt and (
                        reused_stages.get(stage, False)
                        if reused_stages is not None
                        else self._validate_recorded_stage(stage)
                    )
                    if can_reuse:
                        logger.info(
                            "Reuse cached CJK %s outputs (%s)",
                            self.plan.cjk_mode,
                            output_locale,
                        )
                        reused_count += len(self._cjk_stage_paths(output_locale))
                        built_any = True
                        continue
                    self._invalidate_recorded_stage(stage)
                    missing_profiles.append((stage, output_locale))

                if not missing_profiles:
                    log_task_complete(started_at, f"{reused_count} fonts")
                    continue

                missing_locales = [
                    output_locale for _stage, output_locale in missing_profiles
                ]
                scoped_config = deepcopy(self.font_config)
                scoped_config.cjk.entries = [entry]
                output_locale_set = set(missing_locales)
                if self.plan.cjk_mode == "variable":
                    build_cjk_extended_variable_outputs(
                        scoped_config,
                        context,
                        process_executor,
                        output_locale_set,
                        started_at=started_at,
                    )
                else:
                    build_cjk_extended_static_outputs(
                        scoped_config,
                        context,
                        self.target_styles,
                        process_executor,
                        output_locale_set,
                        started_at=started_at,
                    )

                output_error: FileNotFoundError | None = None
                for stage, output_locale in missing_profiles:
                    try:
                        self._mark_stage_rebuilt(
                            stage,
                            self._cjk_stage_expected_paths(output_locale),
                        )
                    except FileNotFoundError as error:  # noqa: PERF203
                        if output_error is None:
                            output_error = error
                if output_error is not None:
                    raise output_error
                built_any = True
            context.is_cjk_built = built_any
        else:
            if is_ci():
                set_log_task("cjk")
                logger.debug("Skip CJK outputs because no locale is selected")
            else:
                log_task(
                    TaskName.CJK,
                    "Skip CJK outputs: reason=no CJK locale selected",
                )

    def prepare_output_root(self) -> None:
        if not self.should_use_cache:
            logger.info("Cache disabled: rebuild requested")
            shutil.rmtree(self.runtime_context.output_dir, ignore_errors=True)
            shutil.rmtree(self.runtime_context.output_woff2, ignore_errors=True)
        else:
            self._cache_matches_build()
        ensure_base_output_dirs(self.runtime_context, self.plan)

    def start_build_timer(self) -> None:
        self.start_time = time.time()
        cjk_entries = self.font_config.get_selected_cjk_entries()
        cjk_summary = "off"
        if cjk_entries:
            locales = ", ".join(entry.display_name for entry in cjk_entries)
            cjk_summary = f"{self.font_config.cjk_output_format} ({locales})"
        options = [
            label
            for enabled, label in (
                (self.font_config.use_hinted, "hinting"),
                (self.font_config.enable_ligature, "ligatures"),
            )
            if enabled
        ]
        details = [
            f"  Formats: {', '.join(item.upper() for item in self.font_config.formats)}",
            f"  Styles: {', '.join(self.target_styles) if self.target_styles else 'all'}",
            f"  Options: {', '.join(options) or 'none'}",
            f"  Nerd Font: {'on' if self.font_config.nerd_font.enable else 'off'}",
            f"  CJK: {cjk_summary}",
            f"  Cache: {'on' if self.font_config.cache else 'off'}",
        ]
        if self.font_config.archive:
            details.append("  Archive: on")
        if self.font_config.width != "default":
            details.append(
                "  Width: "
                f"{self.font_config.width} "
                f"({self.font_config.glyph_width} -> "
                f"{self.font_config.get_target_width()}, "
                f"suffix {self.font_config.get_width_name()})",
            )
        if self.font_config.line_height != 1:
            details.append(f"  Line height: {self.font_config.line_height:g}")
        version = self.font_config.version_str.removeprefix("Version ")
        log_task(
            TaskName.BUILD,
            "%s %s\n%s",
            self.font_config.family_name,
            version,
            "\n".join(details),
        )

    def base_formats_to_build(
        self,
        required_formats: tuple[BaseCompileFormat, ...] | None = None,
    ) -> tuple[BaseCompileFormat, ...]:
        """Return only the base formats that are missing from the cache."""
        targets = (
            self.plan.required_base_formats
            if required_formats is None
            else required_formats
        )
        if not self.should_use_cache:
            return targets

        missing_formats: list[BaseCompileFormat] = []
        for build_format in targets:
            if self._has_cached_base_format(build_format):
                self._cache_tracker.log_cache_reuse(build_format)
            else:
                self._invalidate_recorded_stage(build_format)
                missing_formats.append(build_format)
        return tuple(missing_formats)

    def _cache_matches_build(self) -> bool:
        return self._cache_tracker.cache_matches_build()

    def _has_cached_base_format(
        self,
        build_format: BaseCompileFormat,
    ) -> bool:
        return self._validate_cached_stage(
            build_format,
            self._base_stage_expected_paths(build_format),
        )

    def _base_stage_expected_paths(
        self,
        stage: str,
        runtime_context: BuildRuntimeContext | None = None,
    ) -> list[Path]:
        return expected_base_stage_paths(
            stage,
            self.font_config,
            runtime_context or self.runtime_context,
            self.target_styles,
        )

    def _validate_cached_stage(
        self,
        stage: str,
        paths: list[Path],
    ) -> bool:
        return self._cache_tracker.validate_cached_stage(stage, paths)

    def _validate_recorded_stage(self, stage: str) -> bool:
        return self._cache_tracker.validate_recorded_stage(
            stage,
            self._cjk_stage_targets(),
            self._nf_stage_expected_paths(),
            self._nf_variable_stage_expected_paths(),
            self._cjk_stage_expected_paths,
        )

    def _nf_stage_expected_paths(self) -> list[Path]:
        return expected_nf_stage_paths(
            self.font_config,
            self.runtime_context,
            self.target_styles,
        )

    def _nf_variable_stage_expected_paths(self) -> list[Path]:
        return expected_nf_variable_stage_paths(
            self.font_config,
            self.runtime_context,
        )

    def _invalidate_recorded_stage(self, stage: str) -> None:
        self._cache_tracker.invalidate_recorded_stage(stage)

    def _mark_stage_rebuilt(self, stage: str, paths: list[Path]) -> None:
        self._cache_tracker.mark_stage_rebuilt(stage, paths)

    def _stage_cache_identity(self, stage: str) -> str:
        return self._cache_tracker.stage_cache_identity(
            stage, self._cjk_stage_targets()
        )

    def should_build_hinted_ttf(
        self,
        base_formats: tuple[BaseCompileFormat, ...],
    ) -> bool:
        if not self.plan.build_autohint:
            return False
        if "ttf" in base_formats:
            return True
        if not self.should_use_cache:
            return True
        if self._has_cached_hinted_ttf():
            logger.info("Reuse cached TTF-AutoHint outputs")
            logger.debug(
                "Cached TTF-AutoHint output path: %s",
                self.runtime_context.output_ttf_hinted,
            )
            return False
        return True

    def _has_cached_hinted_ttf(self) -> bool:
        return self._validate_cached_stage(
            "ttf-autohint",
            self._base_stage_expected_paths("ttf-autohint"),
        )

    def reuse_base_output_cache(
        self,
        runtime_context: BuildRuntimeContext | None = None,
    ) -> None:
        context = runtime_context or self.runtime_context
        candidate_paths = [
            *self._base_stage_expected_paths("variable", context),
            *self._base_stage_expected_paths("ttf", context),
            *self._base_stage_expected_paths("otf", context),
            *self._base_stage_expected_paths("ttf-autohint", context),
        ]
        for candidate in candidate_paths:
            if candidate.is_file():
                self.runtime_context.resolved_vertical_metric = (
                    read_font_vertical_metric(candidate)
                )
                if context is not self.runtime_context:
                    context.resolved_vertical_metric = (
                        self.runtime_context.resolved_vertical_metric
                    )
                logger.debug("Reuse cached base font outputs from %s", candidate)
                return
        logger.debug("Reuse cached downstream outputs without materialized base fonts")

    def should_build_woff2_outputs(
        self,
        base_formats: tuple[BaseCompileFormat, ...] = (),
    ) -> bool:
        if not self.plan.build_woff2:
            return False
        if "ttf" in base_formats or not self.should_use_cache:
            return True
        expected = self._base_stage_expected_paths("woff2")
        if not self._validate_cached_stage("woff2", expected):
            return True
        logger.info("Reuse cached WOFF2 outputs")
        logger.debug("Cached WOFF2 output path: %s", self.runtime_context.output_woff2)
        return False

    def write_build_config(self) -> None:
        write_json(
            Path(self.runtime_context.output_dir) / "build-config.json",
            self.font_config.to_build_record(),
            indent=4,
            atomic=True,
        )

    def write_build_record(self) -> None:
        """Write the public config and the completed cache record."""
        self.write_build_config()
        self.write_cache_record()

    def _requested_cache_stages(self) -> list[str]:
        return self.plan.requested_stages(self.font_config)

    def write_cache_record(self) -> None:
        self._cache_tracker.write_cache_record(
            self._requested_cache_stages(),
            self._cjk_stage_targets(),
        )

    def archive_outputs(self) -> None:
        started_at = log_task(TaskName.ARCHIVE, "Archive build outputs")
        archive_dir_name = "archive"
        archive_dir = join_path(self.runtime_context.output_dir, archive_dir_name)
        makedirs(archive_dir, exist_ok=True)

        archive_count = 0
        output_root = Path(self.runtime_context.output_dir)
        for output_path in sorted(output_root.iterdir(), key=lambda path: path.name):
            file_name = output_path.name
            if (
                not output_path.is_dir()
                or file_name == archive_dir_name
                or file_name in IGNORED_OUTPUT_DIRS
            ):
                continue

            suffix = ""
            cjk_locale_names = {
                entry.locale_name
                for entry in self.font_config.get_selected_cjk_entries()
            }
            cjk_archive_dirs = {locale_name.upper() for locale_name in cjk_locale_names}
            nf_directory_name = self.font_config.get_nf_variant().directory_name
            nf_cjk_archive_dirs = {
                f"{nf_directory_name}-{locale_name}".upper()
                for locale_name in cjk_locale_names
            }
            if (
                file_name
                in {nf_directory_name, *cjk_archive_dirs, *nf_cjk_archive_dirs}
                and not self.font_config.use_hinted
            ):
                suffix = "-unhinted"

            _, zip_file_name_without_ext = archive_fonts(
                family_name_compact=self.font_config.family_name_compact,
                suffix=suffix,
                source_file_or_dir_path=output_path,
                build_config_path=join_path(
                    self.runtime_context.output_dir,
                    "build-config.json",
                ),
                target_parent_dir_path=archive_dir,
            )
            archive_count += 1
            logger.info(
                "Saved archive to %s",
                join_path(archive_dir, f"{zip_file_name_without_ext}.zip"),
            )
        log_task_complete(started_at, f"{archive_count} archives")

    def finish_build(self) -> None:
        freeze_str = (
            self.font_config.freeze_config_str
            if self.font_config.freeze_config_str != ""
            else "default config"
        )
        time_diff = time.time() - self.start_time
        output_root = Path(self.runtime_context.output_dir).resolve()
        cjk_locales = (
            ", ".join(
                entry.locale_name
                for entry in self.font_config.get_selected_cjk_entries()
            )
            or "none"
        )
        log_task(
            TaskName.BUILD,
            "Build completed, took %.2fs:\n"
            "  Directory: %s\n"
            "  Family: %s\n"
            "  Width: %s units\n"
            "  Feature configuration: %s\n"
            "  Nerd Font: %s\n"
            "  CJK: %s (%s)",
            time_diff,
            output_root,
            self.font_config.family_name,
            self.font_config.get_target_width(),
            freeze_str,
            "built" if self.runtime_context.is_nf_built else "not built",
            cjk_locales,
            "built" if self.runtime_context.is_cjk_built else "not built",
        )


def main(args: list[str] | None = None, version: str | None = None) -> None:
    from scripts.config.cli import parse_args

    resolved_version = version or version_tag()
    parsed_args = parse_args(args, version=resolved_version)
    use_debug_log_default = parsed_args.debug and ENVIRONMENT_VARIABLE not in environ
    if use_debug_log_default:
        environ[ENVIRONMENT_VARIABLE] = "DEBUG"
    try:
        configure_logging()
        resolver = BuildConfigResolver(version_tag=resolved_version)
        font_config = resolver.resolve(parsed_args)
        runtime_context = BuildRuntimeContext.from_config(font_config)

        if parsed_args.dry:
            if is_ci():
                print(json.dumps(font_config.to_dict(), indent=4))
            else:
                print("resolved_config:", json.dumps(font_config.to_dict(), indent=4))
                print(
                    "runtime_context:",
                    json.dumps(runtime_context.to_dict(font_config), indent=4),
                )
            return

        MapleBuildPipeline(font_config, runtime_context).build()
    except BuildDependencyError as error:
        logger.error("Build failed: %s", error)
        raise SystemExit(1) from error
    finally:
        if use_debug_log_default:
            del environ[ENVIRONMENT_VARIABLE]
