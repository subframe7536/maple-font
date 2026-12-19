from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.artifacts import (
    expected_base_stage_paths,
    expected_cjk_stage_paths,
    expected_nf_stage_paths,
    expected_nf_variable_stage_paths,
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
        if stage == "nf":
            paths = self.nf_paths()
        elif stage == "nf-variable":
            paths = self.nf_variable_paths()
        elif target := self.plan.cjk_targets.get(stage):
            if target.entry.common_options.clean_cache:
                return False
            paths = self.cjk_paths(target.output_locale)
        else:
            paths = self.base_paths(stage)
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
        """Save private upstream outputs before their workspace is removed."""
        context = execution.context
        if self.font_config.cache and not self.font_config.cleanup:
            built: list[str] = list(execution.base_formats)
            if execution.build_autohint:
                built.append("ttf-autohint")
            for stage in built:
                if stage not in self.requested_stages:
                    self.cache.save_internal(stage, self.base_paths(stage, context))
        self.runtime_context.resolved_vertical_metric = context.resolved_vertical_metric
        self.runtime_context.is_nf_built = context.is_nf_built
        self.runtime_context.is_cjk_built = context.is_cjk_built

    def _restore_upstream(self, stage: str, context: BuildRuntimeContext) -> bool:
        """Use the private store only after public output validation misses."""
        if stage not in {"variable", "ttf", "ttf-autohint"}:
            return False
        public = stage in self.requested_stages
        if not public:
            root = Path(context.output_dir) / "temp" / "internal"
            if stage == "variable":
                context.output_variable = str(root / "Variable")
            elif stage == "ttf":
                context.output_ttf = str(root / "TTF")
            else:
                context.output_ttf_hinted = str(root / "TTF-AutoHint")
        paths = self.base_paths(stage, context)
        if not self.cache.restore_internal(stage, paths):
            return False
        if public:
            self.cache.mark_stage_rebuilt(stage, paths)
        return True

    def schedule(self) -> ExecutionPlan:
        """Walk requested outputs upstream, stopping at each validated hit."""
        reused: set[str] = set()
        pending: set[str] = set()
        context = replace(self.runtime_context)

        def visit(stage: str) -> None:
            if stage in reused or stage in pending:
                return
            if self.validate_stage(stage) or self._restore_upstream(stage, context):
                reused.add(stage)
                return
            pending.add(stage)
            if stage in self.requested_stages:
                self.cache.invalidate_recorded_stage(stage)
            for dependency in self.plan.dependencies(self.font_config, stage):
                visit(dependency)

        for target in self.requested_stages:
            visit(target)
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
