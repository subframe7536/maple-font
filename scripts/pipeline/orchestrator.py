#!/usr/bin/env python3
from __future__ import annotations

import json
import shutil
from os import environ
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.config.resolver import BuildConfigResolver
from scripts.config.runtime import BuildRuntimeContext
from scripts.font_ops.metrics import read_font_vertical_metric
from scripts.pipeline.artifacts import (
    cleanup_unselected_base_formats,
    ensure_base_output_dirs,
    expected_base_stage_paths,
    expected_cjk_stage_paths,
    expected_nf_stage_paths,
    expected_nf_variable_stage_paths,
)
from scripts.pipeline.cache import StageCacheTracker
from scripts.pipeline.plan import BaseCompileFormat, BuildPlan
from scripts.pipeline.qa import run_googlefonts_qa
from scripts.pipeline.reporting import (
    archive_build_outputs,
    log_build_finish,
    log_build_start,
)
from scripts.pipeline.stage_runners import (
    build_base_stage,
    build_cjk_stage,
    build_derived_stage,
    prepare_execution_plan,
)
from scripts.utils.errors import BuildDependencyError
from scripts.utils.files import write_json
from scripts.utils.logging import (
    ENVIRONMENT_VARIABLE,
    configure_logging,
    logger,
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
        self._reused_bases: set[str] = set()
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
                self._build_derived_outputs(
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
                )
                if self.should_use_cache and not self.font_config.cleanup:
                    for stage in (
                        *base_formats,
                        *(("ttf-autohint",) if build_autohint else ()),
                    ):
                        if stage not in self._requested_cache_stages():
                            self._cache_tracker.save_internal(
                                stage,
                                self._base_stage_expected_paths(
                                    stage, stage_runtime_context
                                ),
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
            if self.font_config.cleanup:
                shutil.rmtree(
                    Path(self.runtime_context.output_root) / ".cache",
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
        return prepare_execution_plan(self)

    def _build_base_outputs(
        self,
        base_formats: tuple[BaseCompileFormat, ...],
        process_executor: Executor,
        *,
        stage_runtime_context: BuildRuntimeContext | None = None,
    ) -> None:
        build_base_stage(
            self,
            base_formats,
            process_executor,
            stage_runtime_context=stage_runtime_context,
        )

    def _build_derived_outputs(
        self,
        base_formats: tuple[BaseCompileFormat, ...],
        process_executor: Executor,
        *,
        stage_runtime_context: BuildRuntimeContext | None = None,
        build_autohint: bool | None = None,
        reused_stages: dict[str, bool] | None = None,
    ) -> None:
        build_derived_stage(
            self,
            base_formats,
            process_executor,
            stage_runtime_context=stage_runtime_context,
            build_autohint=build_autohint,
            reused_stages=reused_stages,
        )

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
    ) -> None:
        build_cjk_stage(
            self,
            process_executor,
            stage_runtime_context=stage_runtime_context,
            reused_stages=reused_stages,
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
        self.start_time = log_build_start(self.font_config, self.target_styles)

    def _cache_matches_build(self) -> bool:
        return self._cache_tracker.cache_matches_build()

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

    def _stage_cache_identity(self, stage: str) -> dict[str, object]:
        return self._cache_tracker.stage_cache_identity(
            stage, self._cjk_stage_targets()
        )

    def reuse_base_output_cache(
        self,
        runtime_context: BuildRuntimeContext | None = None,
    ) -> None:
        context = runtime_context or self.runtime_context
        candidate_paths = [
            path
            for stage in ("variable", "ttf", "otf", "ttf-autohint")
            if stage in self._reused_bases
            for path in self._base_stage_expected_paths(stage, context)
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

    def write_build_config(self) -> None:
        write_json(
            Path(self.runtime_context.output_dir) / "build-config.json",
            self._cache_tracker.build_record,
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
        archive_build_outputs(
            self.font_config,
            self.runtime_context,
            self._cache_tracker,
            self._requested_cache_stages(),
        )

    def finish_build(self) -> None:
        log_build_finish(self.font_config, self.runtime_context, self.start_time)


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
