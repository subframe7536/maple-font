from __future__ import annotations

import json
import threading
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.pipeline.cache.cjk_bases import CJKBaseRecords
from scripts.pipeline.cache.identity import (
    compilation_identity,
    compute_stage_cache_identity,
)
from scripts.pipeline.cache.inputs import base_cache_identity
from scripts.pipeline.cache.internal import ArtifactSet, compilation_files
from scripts.pipeline.cache.manifest import (
    file_signature,
    output_snapshot,
    read_cache_record,
    stage_identity,
    validated_stage_record,
    write_cache_record,
)
from scripts.pipeline.stage_specs import STAGE_SPECS
from scripts.utils.hashing import hash_json
from scripts.utils.logging import TaskName, log_task, logger

if TYPE_CHECKING:
    from collections.abc import Mapping

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan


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
        self._cache_identity_checked = False
        self._cache_identity_valid = True
        self._cache_record: dict[str, Any] | None = None
        self._validated_stage_records: dict[str, dict[str, object]] = {}
        self._rebuilt_stage_paths: dict[str, list[Path]] = {}
        self._cjk = CJKBaseRecords(
            font_config,
            should_use_cache=self.should_use_cache,
            ensure_loaded=self.cache_matches_build,
            forget_stage=self.invalidate_recorded_stage,
        )
        self._build_identity: dict[str, Any] | None = None
        self._upstream_stamps: dict[str, dict[str, str]] = {}
        self._private_stages: set[str] = set()
        self._build_digest: str | None = None
        self._lock = threading.Lock()

    def preserve_unselected_bases(self) -> None:
        record = read_cache_record(Path(self.runtime_context.output_dir))
        selected = {
            entry.locale_name.lower()
            for entry in self.font_config.get_selected_cjk_entries()
        }
        if record:
            self._cjk.load(record["stages"], skip_locales=selected)

    def cache_matches_build(self) -> bool:
        if not self.should_use_cache:
            return False
        if self._cache_identity_checked:
            return self._cache_identity_valid

        self._cache_identity_checked = True
        self._cache_record = read_cache_record(Path(self.runtime_context.output_dir))
        if self._cache_record:
            self._cjk.load(self._cache_record["stages"])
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

    def current_build_identity(self) -> dict[str, Any]:
        if self._build_identity is None:
            self._build_identity = base_cache_identity(
                self.font_config,
                self.runtime_context,
                self.build_record,
            )
            self._build_identity = json.loads(json.dumps(self._build_identity))
        return self._build_identity

    def log_stage_cache_validation(self, stage: str) -> None:
        spec = STAGE_SPECS.get(stage)
        task = spec.task if spec else None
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

    def _compilation_store(self, files: dict[str, Path]) -> ArtifactSet:
        # Product names encode the requested format and selected static subset.
        key = stage_identity(
            {
                "source": hash_json(
                    compilation_identity(self.current_build_identity())
                ),
                "products": sorted(files),
            },
            "gftools",
        )
        return ArtifactSet(Path(self.runtime_context.output_dir) / ".cache", key)

    def save_compilation(self, outputs: Mapping[str, list[Path]]) -> None:
        if self.should_use_cache and not self.font_config.cleanup:
            files = compilation_files(outputs)
            self._compilation_store(files).save(files)

    def restore_compilation(self, outputs: Mapping[str, list[Path]]) -> bool:
        if not self.should_use_cache:
            return False
        files = compilation_files(outputs)
        return self._compilation_store(files).restore(files)

    def validate_cached_stage(self, stage: str, paths: list[Path]) -> bool:
        if not self.should_use_cache:
            return False
        self.log_stage_cache_validation(stage)
        self.cache_matches_build()
        self._validated_stage_records.pop(stage, None)
        identity = self.stage_cache_identity(stage)
        root = Path(self.runtime_context.output_dir)
        stage_record: dict[str, object] | None = validated_stage_record(
            root, self._cache_record, stage, identity, paths
        )
        if stage_record is None:
            return False
        self._validated_stage_records[stage] = stage_record
        self._note_stamps(stage, paths)
        return True

    def _note_stamps(self, stage: str, paths: list[Path]) -> None:
        self._upstream_stamps[stage] = {p.name: file_signature(p) for p in paths}

    def _dependency_stamps(
        self, stage: str, identity: dict[str, Any]
    ) -> dict[str, str]:
        from scripts.pipeline.artifacts import expected_stage_paths

        if stage in self._private_stages:
            # Private outputs vanish with the build; only their identity
            # (configuration and inputs) feeds downstream stages.
            return {}
        if stage in self._upstream_stamps:
            return self._upstream_stamps[stage]
        paths = expected_stage_paths(
            stage, self.font_config, self.runtime_context, self.plan
        )
        record = ((self._cache_record or {}).get("stages", {})).get(stage)
        if record and record["key"] == identity:
            # Validate the actual public inputs, including removals and edits.
            return {
                path.name: file_signature(path)
                if path.is_file() and not path.is_symlink()
                else "missing"
                for path in paths
            }
        return {}

    def completed_paths(self, stage: str) -> list[Path]:
        if stage in self._rebuilt_stage_paths:
            return self._rebuilt_stage_paths[stage]
        snapshot = self._validated_stage_records.get(stage, {}).get("snapshot")
        if not isinstance(snapshot, dict):
            return []
        return [
            Path(self.runtime_context.output_dir) / name for name in snapshot["files"]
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
            Path(self.runtime_context.output_dir),
            self._cache_record,
        )

    def mark_private(self, stage: str) -> None:
        """Treat an unrequested upstream stage as a throwaway workspace output."""
        self._private_stages.add(stage)

    def mark_stage_rebuilt(self, stage: str, paths: list[Path]) -> None:
        if not paths or any(
            not path.is_file() or path.stat().st_size == 0 for path in paths
        ):
            raise FileNotFoundError(
                f"Stage {stage} did not produce all expected output files"
            )
        with self._lock:
            self._validated_stage_records.pop(stage, None)
            self._rebuilt_stage_paths[stage] = list(paths)
            self._note_stamps(stage, paths)

    def invalidate_variable_base(self, entry: ResolvedCJKBuildEntry) -> None:
        self._cjk.invalidate_variable(entry)

    def missing_static_styles(
        self, entry: ResolvedCJKBuildEntry, styles: list[str]
    ) -> list[str]:
        return self._cjk.missing_static_styles(entry, styles)

    def cjk_base(
        self,
        entry: ResolvedCJKBuildEntry,
        styles: list[str] | None = None,
        *,
        rebuilt: bool = False,
        official: bool = False,
        source_path: Path | None = None,
    ) -> bool:
        """Validate or record a CJK base relative to its configured asset directory."""
        return self._cjk.validate_or_record(
            entry, styles, rebuilt=rebuilt, official=official, source_path=source_path
        )

    def stage_cache_identity(
        self, stage: str, *, for_write: bool = False
    ) -> dict[str, Any]:
        official = False
        official_variable = False
        resolved_base = None
        mode = self.plan.cjk_mode
        if (target := self.plan.cjk_targets.get(stage)) and mode is not None:
            if for_write:
                resolved_base = self._cjk.resolved_identity(target.entry, mode)
            official_variable = self._cjk.is_official(target.entry, "variable")
            official = self._cjk.is_official(target.entry, mode)
        dependencies = {
            name: self.stage_cache_identity(name)
            for name in self.plan.dependencies(stage)
        }
        identity = compute_stage_cache_identity(
            self.font_config,
            self.runtime_context,
            self.plan,
            self.build_record,
            stage,
            dependencies,
            official_base=official,
            official_variable=official_variable,
            resolved_base=resolved_base,
        )
        if stage in {"variable", "ttf", "otf"}:
            if self._build_digest is None:
                self._build_digest = hash_json(self.current_build_identity())
            identity["inputs"]["base"] = self._build_digest
        if dependencies:
            identity["inputs"]["upstream_files"] = {
                name: self._dependency_stamps(name, key)
                for name, key in dependencies.items()
            }
        return identity

    def write_cache_record(
        self,
        requested_stages: list[str],
    ) -> None:
        log_task(TaskName.BUILD, "Write cache record", force_separator=True)
        root = Path(self.runtime_context.output_dir)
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
                key = self.stage_cache_identity(stage, for_write=True)
                stages[stage] = {
                    "key": key,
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
        stages.update(self._cjk.records)
        record: dict[str, Any] = {
            "base": self.current_build_identity(),
            "stages": stages,
        }
        write_cache_record(root, record)
        self._cache_record = record
        self._cache_identity_checked = True
        self._cache_identity_valid = True
