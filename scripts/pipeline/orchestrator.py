#!/usr/bin/env python3
from __future__ import annotations

import json
import shutil
from os import environ
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.config.resolver import BuildConfigResolver
from scripts.config.runtime import BuildRuntimeContext
from scripts.pipeline.artifacts import (
    cleanup_unselected_base_formats,
    ensure_base_output_dirs,
)
from scripts.pipeline.qa import run_googlefonts_qa
from scripts.pipeline.reporting import (
    archive_build_outputs,
    log_build_finish,
    log_build_start,
)
from scripts.pipeline.session import BuildSession
from scripts.pipeline.stages.base import build_base_stage
from scripts.pipeline.stages.cjk import build_cjk_stage
from scripts.pipeline.stages.derived import build_derived_stage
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
    from scripts.config.base import ResolvedConfig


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
        self.session = BuildSession(font_config, runtime_context)
        self.plan = self.session.plan
        self.cache = self.session.cache
        self.target_styles = self.plan.target_styles
        self.start_time = 0.0

    def build(self) -> None:
        self.start_build_timer()
        self.prepare_output_root()

        try:
            execution = self.session.schedule()
            needs_executor = bool(
                execution.base_formats
                or execution.build_autohint
                or any(
                    stage not in execution.reused
                    for stage in self.session.requested_stages
                )
            )
            process_executor = (
                SynchronousExecutor()
                if self.font_config.pool_size <= 1 or not needs_executor
                else create_process_executor(
                    max_workers=self.font_config.pool_size,
                    fallback_to_threads=True,
                )
            )
            with process_executor:
                build_base_stage(self.session, execution, process_executor)
                build_derived_stage(self.session, execution, process_executor)
                build_cjk_stage(self.session, execution, process_executor)
                self.session.finish_stages(execution)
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

    def prepare_output_root(self) -> None:
        if not self.should_use_cache:
            logger.info("Cache disabled: rebuild requested")
            self.cache.preserve_unselected_bases()
            shutil.rmtree(self.runtime_context.output_dir, ignore_errors=True)
            shutil.rmtree(self.runtime_context.output_woff2, ignore_errors=True)
        else:
            self.cache.cache_matches_build()
        ensure_base_output_dirs(self.runtime_context, self.plan)

    def start_build_timer(self) -> None:
        self.start_time = log_build_start(self.font_config, self.target_styles)

    def write_build_config(self) -> None:
        write_json(
            Path(self.runtime_context.output_dir) / "build-config.json",
            self.cache.build_record,
            indent=4,
            atomic=True,
        )

    def write_build_record(self) -> None:
        """Write the public config and the completed cache record."""
        self.write_build_config()
        self.write_cache_record()

    def write_cache_record(self) -> None:
        self.cache.write_cache_record(self.session.requested_stages)

    def archive_outputs(self) -> None:
        archive_build_outputs(
            self.font_config,
            self.runtime_context,
            self.cache,
            self.session.requested_stages,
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
