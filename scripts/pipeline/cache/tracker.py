from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from scripts.cjk.assets import static_base_dir
from scripts.cjk.cache import variable_paths
from scripts.pipeline.artifacts import base_cache_identity
from scripts.pipeline.cache.identity import (
    cjk_base_identity,
    compute_stage_cache_identity,
)
from scripts.pipeline.cache.internal import (
    internal_stage_root,
    restore_internal_paths,
    save_internal_paths,
)
from scripts.pipeline.cache.internal import (
    restore_internal_dir as restore_internal_dir_store,
)
from scripts.pipeline.cache.internal import (
    save_internal_dir as save_internal_dir_store,
)
from scripts.pipeline.cache.manifest import (
    output_snapshot,
    read_cache_record,
    relative_cache_path,
    validated_stage_record,
    write_cache_record,
)
from scripts.utils.logging import TaskName, log_task, logger

if TYPE_CHECKING:
    from collections.abc import Callable

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan

_CACHE_STAGE_TASKS = {
    "variable": TaskName.VARIABLE,
    "ttf": TaskName.TTF,
    "otf": TaskName.OTF,
    "ttf-autohint": TaskName.TTF_AUTOHINT,
    "woff2": TaskName.WOFF2,
    "nf": TaskName.NERD_FONT,
    "nf-variable": TaskName.NERD_FONT,
}


class StageCacheTracker:
    """Manages cache validation, stage identities, and cache persistence."""

    def __init__(
        self,
        font_config: ResolvedConfig,
        runtime_context: BuildRuntimeContext,
        plan: BuildPlan,
    ) -> None:
        self.font_config = font_config
        self.build_record = font_config.to_build_record()
        self.runtime_context = runtime_context
        self.plan = plan
        self.should_use_cache = font_config.cache
        self.target_styles = plan.target_styles
        self._cache_identity_checked = False
        self._cache_identity_valid = True
        self._cache_reuse_logged: set[str] = set()
        self._cache_record: dict[str, Any] | None = None
        self._validated_stage_records: dict[str, dict[str, object]] = {}
        self._rebuilt_stage_paths: dict[str, list[Path]] = {}
        self._cjk_bases: dict[str, dict[str, Any]] = {}
        self._fresh_bases: set[str] = set()
        self._build_identity: dict[str, object] | None = None

    def cache_matches_build(self) -> bool:
        if not self.should_use_cache or self._cache_identity_checked:
            return self._cache_identity_valid

        self._cache_identity_checked = True
        self._cache_record = read_cache_record(Path(self.runtime_context.output_root))
        if self._cache_record:
            # CJK bases do not depend on the Latin build identity.
            self._cjk_bases = {
                name: value
                for name, value in self._cache_record["stages"].items()
                if name.endswith(("-static-base", "-variable-base"))
            }
        if (
            not self._cache_record
            or self._cache_record["base"] != self.current_build_identity()
        ):
            if self._cache_record:
                previous = self._cache_record["base"]
                fields = [
                    name
                    for name, value in self.current_build_identity().items()
                    if previous.get(name) != value
                ]
                logger.info("Cache miss: shared inputs changed (%s)", ", ".join(fields))
            self._cache_record = None
            self._cache_identity_valid = False
        return self._cache_identity_valid

    def current_build_identity(self) -> dict[str, object]:
        if self._build_identity is None:
            self._build_identity = base_cache_identity(
                self.font_config,
                self.runtime_context,
                self.build_record,
            )
            self._build_identity = json.loads(json.dumps(self._build_identity))
        return self._build_identity

    def log_cache_reuse(
        self,
        build_format: Literal["variable", "ttf", "otf"],
    ) -> None:
        if build_format in self._cache_reuse_logged:
            return
        self._cache_reuse_logged.add(build_format)
        output_dir = {
            "variable": self.runtime_context.output_variable,
            "ttf": self.runtime_context.output_ttf,
            "otf": self.runtime_context.output_otf,
        }[build_format]
        logger.info("Reuse cached %s outputs", build_format.upper())
        logger.debug("Cached %s output path: %s", build_format, output_dir)

    def log_stage_cache_validation(self, stage: str) -> None:
        task = _CACHE_STAGE_TASKS.get(stage)
        if task is not None:
            log_task(
                task,
                "Validate stage cache: stage=%s",
                stage,
                force_separator=True,
            )
            return

        logger.info(
            "Validate stage cache: stage=%s",
            stage,
        )

    def stage_cache_record_available(self, stage: str) -> bool:
        if self.cache_matches_build():
            return True
        logger.info(
            "Cache miss: stage=%s, reason=missing-cache-record path=%s",
            stage,
            "build-cache.json",
        )
        return False

    def validate_cached_stage(
        self,
        stage: str,
        paths: list[Path],
    ) -> bool:
        if not self.should_use_cache:
            return False
        self.log_stage_cache_validation(stage)
        return self.validate_cached_stage_after_log(stage, paths)

    def validate_cached_stage_after_log(
        self,
        stage: str,
        paths: list[Path],
        cjk_targets: list[tuple[str, ResolvedCJKBuildEntry, str]] | None = None,
    ) -> bool:
        self._validated_stage_records.pop(stage, None)
        if not self.stage_cache_record_available(stage):
            return False
        identity = self.stage_cache_identity(stage, cjk_targets)
        stage_record = validated_stage_record(
            Path(self.runtime_context.output_root),
            self._cache_record,
            stage,
            identity,
            paths,
        )
        if stage_record is None:
            previous = (self._cache_record or {}).get("stages", {}).get(stage)
            if isinstance(previous, dict) and isinstance(previous.get("key"), dict):
                changed = [
                    f"{group}.{name}"
                    for group in ("inputs", "dependencies")
                    for name, value in identity[group].items()
                    if previous["key"].get(group, {}).get(name) != value
                ]
                if changed:
                    logger.info(
                        "Changed inputs: stage=%s, fields=%s", stage, ", ".join(changed)
                    )
            return False
        self._validated_stage_records[stage] = stage_record
        return True

    def validate_recorded_stage(
        self,
        stage: str,
        cjk_targets: list[tuple[str, ResolvedCJKBuildEntry, str]],
        nf_expected_paths: list[Path],
        nf_variable_expected_paths: list[Path],
        cjk_expected_paths_fn: Callable[[str], list[Path]],
    ) -> bool:
        if not self.should_use_cache:
            return False
        self.log_stage_cache_validation(stage)
        if not self.stage_cache_record_available(stage):
            return False
        stages = (self._cache_record or {}).get("stages")
        stage_record = stages.get(stage) if isinstance(stages, dict) else None
        if not isinstance(stage_record, dict):
            logger.info("Cache miss: stage=%s, reason=missing-record", stage)
            return False
        snapshot = stage_record.get("snapshot")
        files = snapshot.get("files") if isinstance(snapshot, dict) else None
        if not isinstance(files, dict) or not files:
            logger.info("Cache miss: stage=%s, reason=missing-output", stage)
            return False
        if stage in {"nf", "nf-variable"}:
            return self.validate_cached_stage_after_log(
                stage,
                nf_expected_paths if stage == "nf" else nf_variable_expected_paths,
            )
        root = Path(self.runtime_context.output_root)
        cjk_stages = {
            target_stage for target_stage, _entry, _output_locale in cjk_targets
        }
        if stage not in cjk_stages:
            try:
                if not all(isinstance(relative, str) for relative in files):
                    raise ValueError("cache file list is invalid")
                paths = [root / Path(relative) for relative in sorted(files)]
                if any(
                    relative_cache_path(root, path) != relative
                    for relative, path in zip(sorted(files), paths, strict=False)
                ):
                    raise ValueError("cache path is outside the output root")
            except ValueError:
                logger.info("Cache miss: stage=%s, reason=invalid-record", stage)
                return False
            return self.validate_cached_stage_after_log(
                stage,
                paths,
            )

        cjk_target = next(
            (
                (entry, output_locale)
                for target_stage, entry, output_locale in cjk_targets
                if target_stage == stage
            ),
            None,
        )
        if cjk_target is None:
            raise ValueError(f"Unknown CJK stage: {stage}")
        entry, output_locale = cjk_target
        if entry.common_options.clean_cache:
            return False
        paths = cjk_expected_paths_fn(output_locale)
        expected_files = {
            path.resolve().relative_to(root.resolve()).as_posix() for path in paths
        }
        if (
            not all(isinstance(relative, str) for relative in files)
            or set(files) != expected_files
        ):
            logger.info("Cache miss: stage=%s, reason=missing-output", stage)
            return False
        return self.validate_cached_stage_after_log(
            stage,
            paths,
            cjk_targets,
        )

    def internal_root(self, stage: str) -> Path:
        return internal_stage_root(self, stage)

    def save_internal(self, stage: str, paths: list[Path]) -> None:
        save_internal_paths(self, stage, paths)

    def restore_internal(self, stage: str, paths: list[Path]) -> bool:
        return restore_internal_paths(self, stage, paths)

    def save_internal_dir(
        self, stage: str, source_dir: Path, pattern: str = "*.ttf"
    ) -> None:
        save_internal_dir_store(self, stage, source_dir, pattern)

    def restore_internal_dir(
        self,
        stage: str,
        target_dir: Path,
        *,
        required_styles: list[str] | None = None,
    ) -> bool:
        return restore_internal_dir_store(
            self, stage, target_dir, required_styles=required_styles
        )

    def completed_paths(self, stage: str) -> list[Path]:
        if stage in self._rebuilt_stage_paths:
            return self._rebuilt_stage_paths[stage]
        snapshot = self._validated_stage_records.get(stage, {}).get("snapshot")
        if not isinstance(snapshot, dict):
            return []
        return [
            Path(self.runtime_context.output_root) / name for name in snapshot["files"]
        ]

    def invalidate_recorded_stage(self, stage: str) -> None:
        self._validated_stage_records.pop(stage, None)
        self._rebuilt_stage_paths.pop(stage, None)
        if not self.should_use_cache or self._cache_record is None:
            return
        stages = self._cache_record.get("stages")
        if not isinstance(stages, dict) or stage not in stages:
            return
        del stages[stage]
        write_cache_record(
            Path(self.runtime_context.output_root),
            self._cache_record,
        )

    def mark_stage_rebuilt(self, stage: str, paths: list[Path]) -> None:
        if not paths or any(
            not path.is_file() or path.stat().st_size == 0 for path in paths
        ):
            raise FileNotFoundError(
                f"Stage {stage} did not produce all expected output files"
            )
        self._validated_stage_records.pop(stage, None)
        self._rebuilt_stage_paths[stage] = list(paths)

    def cjk_base(
        self,
        entry: ResolvedCJKBuildEntry,
        styles: list[str] | None = None,
        *,
        rebuilt: bool = False,
    ) -> bool:
        """Validate or record a base relative to its configured asset directory."""
        self.cache_matches_build()
        config = entry.build_config
        root = config.output.dir
        key = cjk_base_identity(
            self.font_config,
            entry,
            "static" if styles is not None else "variable",
        )
        stage = key["stage"]
        paths = (
            list(variable_paths(config))
            if styles is None
            else [
                static_base_dir(config)
                / f"{config.naming.static_file_prefix}-{style}.ttf"
                for style in styles
            ]
        )
        if rebuilt:
            if not paths or any(not p.is_file() or not p.stat().st_size for p in paths):
                raise FileNotFoundError(f"Incomplete CJK base: {stage}")
            self._cjk_bases[stage] = {
                "key": key,
                "snapshot": output_snapshot(root, stage, paths),
            }
            self._fresh_bases.add(stage)
            return True
        can_reuse = stage in self._fresh_bases or (
            self.should_use_cache and not entry.common_options.clean_cache
        )
        if can_reuse and validated_stage_record(
            root, {"stages": self._cjk_bases}, stage, key, paths
        ):
            return True
        self._cjk_bases.pop(stage, None)
        self.invalidate_recorded_stage(stage)
        return False

    def stage_cache_identity(
        self,
        stage: str,
        cjk_targets: list[tuple[str, ResolvedCJKBuildEntry, str]] | None = None,
    ) -> dict[str, Any]:
        return compute_stage_cache_identity(
            self.font_config,
            self.runtime_context,
            self.plan,
            self.build_record,
            stage,
            cjk_targets,
            resolve_dependency=self.stage_cache_identity,
        )

    def write_cache_record(
        self,
        requested_stages: list[str],
        cjk_targets: list[tuple[str, ResolvedCJKBuildEntry, str]],
    ) -> None:
        log_task(TaskName.BUILD, "Write cache record", force_separator=True)
        root = Path(self.runtime_context.output_root)
        stages: dict[str, dict[str, object]] = {}
        if self.should_use_cache and isinstance(self._cache_record, dict):
            existing_stages = self._cache_record.get("stages")
            if isinstance(existing_stages, dict):
                for existing_stage, existing_record in existing_stages.items():
                    if (
                        isinstance(existing_stage, str)
                        and isinstance(existing_record, dict)
                        and existing_stage not in requested_stages
                    ):
                        stages[existing_stage] = deepcopy(existing_record)
        for stage in requested_stages:
            rebuilt_paths = self._rebuilt_stage_paths.get(stage)
            if rebuilt_paths is not None:
                if any(
                    not path.is_file() or path.stat().st_size == 0
                    for path in rebuilt_paths
                ):
                    raise FileNotFoundError(
                        f"Stage {stage} outputs changed before cache recording"
                    )
                stages[stage] = {
                    "key": self.stage_cache_identity(stage, cjk_targets),
                    "snapshot": output_snapshot(
                        root,
                        stage,
                        rebuilt_paths,
                    ),
                }
                continue
            validated_record = self._validated_stage_records.get(stage)
            if validated_record is not None:
                stages[stage] = validated_record
        stages.update(self._cjk_bases)
        record: dict[str, Any] = {
            "base": self.current_build_identity(),
            "stages": stages,
        }
        write_cache_record(root, record)
        self._cache_record = record
        self._cache_identity_checked = True
        self._cache_identity_valid = True
