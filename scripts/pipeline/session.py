from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.artifacts import (
    expected_base_stage_paths,
    expected_cjk_stage_paths,
    expected_nf_stage_paths,
    expected_nf_variable_stage_paths,
    expected_stage_paths,
)
from scripts.pipeline.cache import StageCacheTracker
from scripts.pipeline.plan import BaseCompileFormat, BuildPlan

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


@dataclass(frozen=True)
class ExecutionPlan:
    """Work remaining after resolving the requested stages against the cache."""

    base_formats: tuple[BaseCompileFormat, ...]
    build_autohint: bool
    context: BuildRuntimeContext
    reused: frozenset[str]


class BuildSession:
    """Own the plan, output paths and cache for one invocation."""

    def __init__(
        self, font_config: ResolvedConfig, runtime_context: BuildRuntimeContext
    ) -> None:
        self.font_config = font_config
        self.runtime_context = runtime_context
        self.plan = BuildPlan.from_config(font_config)
        self.requested_stages = self.plan.requested_stages()
        self.cache = StageCacheTracker(font_config, runtime_context, self.plan)
        self.target_styles = self.plan.target_styles

    def validate_stage(self, stage: str) -> bool:
        target = self.plan.cjk_targets.get(stage)
        if target is not None and target.entry.common_options.clean_cache:
            return False
        paths = expected_stage_paths(
            stage, self.font_config, self.runtime_context, self.plan
        )
        return self.cache.validate_cached_stage(stage, paths)

    def cjk_paths(self, output_locale: str) -> list[Path]:
        return expected_cjk_stage_paths(
            output_locale,
            self.plan.cjk_mode,
            self.font_config,
            self.runtime_context,
            self.target_styles,
        )

    def existing_cjk_paths(self, output_locale: str) -> list[Path]:
        return [path for path in self.cjk_paths(output_locale) if path.is_file()]

    def base_paths(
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

    def nf_paths(self) -> list[Path]:
        return expected_nf_stage_paths(
            self.font_config,
            self.runtime_context,
            self.target_styles,
        )

    def nf_variable_paths(self) -> list[Path]:
        return expected_nf_variable_stage_paths(
            self.font_config,
            self.runtime_context,
        )

    def finish_stages(self, execution: ExecutionPlan) -> None:
        """Copy state discovered by the stages back to the shared runtime context."""
        context = execution.context
        self.runtime_context.resolved_vertical_metric = context.resolved_vertical_metric
        self.runtime_context.is_nf_built = context.is_nf_built
        self.runtime_context.is_cjk_built = context.is_cjk_built

    def schedule(self) -> ExecutionPlan:
        """Walk requested outputs upstream, stopping at each validated hit."""
        reused: set[str] = set()
        pending: set[str] = set()
        context = replace(self.runtime_context)

        def visit(stage: str) -> None:
            if stage in reused or stage in pending:
                return
            if self.validate_stage(stage):
                reused.add(stage)
                return
            pending.add(stage)
            if stage in self.requested_stages:
                self.cache.invalidate_recorded_stage(stage)
            for dependency in self.plan.dependencies(self.font_config, stage):
                visit(dependency)

        for target in self.requested_stages:
            visit(target)
        # Unrequested upstream formats are built in a private workspace.
        private = Path(context.output_dir) / "temp" / "internal"
        for stage, attr, name in (
            ("variable", "output_variable", "Variable"),
            ("ttf", "output_ttf", "TTF"),
            ("ttf-autohint", "output_ttf_hinted", "TTF-AutoHint"),
        ):
            if stage in pending and stage not in self.requested_stages:
                setattr(context, attr, str(private / name))
                self.cache.mark_private(stage)
        base_formats = tuple(
            fmt for fmt in self.plan.required_base_formats if fmt in pending
        )
        need_autohint = "ttf-autohint" in pending

        context.ttf_base_dir = (
            context.output_ttf_hinted
            if self.font_config.use_hinted
            else context.output_ttf
        )
        return ExecutionPlan(base_formats, need_autohint, context, frozenset(reused))
