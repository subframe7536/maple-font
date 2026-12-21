from __future__ import annotations

import json
import threading
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.cjk.assets import static_base_dir, static_style_names
from scripts.cjk.cache import variable_paths
from scripts.pipeline.cache.identity import (
    cjk_base_identity,
    compute_stage_cache_identity,
)
from scripts.pipeline.cache.inputs import base_cache_identity
from scripts.pipeline.cache.internal import (
    cached_raw_paths,
    internal_stage_root,
    restore_internal_paths,
    save_internal_paths,
)
from scripts.pipeline.cache.internal import (
    save_internal_dir as save_internal_dir_store,
)
from scripts.pipeline.cache.manifest import (
    file_signature,
    output_snapshot,
    read_cache_record,
    relative_cache_path,
    validated_stage_record,
    write_cache_record,
)
from scripts.utils.logging import TaskName, log_task, logger

if TYPE_CHECKING:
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
        self._cache_record: dict[str, Any] | None = None
        self._validated_stage_records: dict[str, dict[str, object]] = {}
        self._rebuilt_stage_paths: dict[str, list[Path]] = {}
        self._cjk_bases: dict[str, dict[str, Any]] = {}
        self._fresh_bases: set[str] = set()
        self._resolved_bases: set[str] = set()
        self._build_identity: dict[str, object] | None = None
        self._lock = threading.Lock()

    def preserve_unselected_bases(self) -> None:
        record = read_cache_record(Path(self.runtime_context.output_root))
        selected = {
            entry.locale_name.lower()
            for entry in self.font_config.get_selected_cjk_entries()
        }
        if record:
            self._cjk_bases = {
                k: v
                for k, v in record["stages"].items()
                if k.endswith(("-static-base", "-variable-base"))
                and k.rsplit("-", 2)[0] not in selected
            }

    def cache_matches_build(self) -> bool:
        if not self.should_use_cache:
            return False
        if self._cache_identity_checked:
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
        self._validated_stage_records.pop(stage, None)
        if not self.stage_cache_record_available(stage):
            return False
        identity = self.stage_cache_identity(stage)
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
        # Preserve a complete public upstream before pruning a subset build.
        if (
            self._cache_record
            and stage in ("ttf", "ttf-autohint")
            and not self.font_config.cleanup
            and stage in self.plan.requested_stages()
        ):
            previous = self._cache_record["stages"][stage]
            if previous["key"] != identity:
                root = Path(self.runtime_context.output_root)
                full = [root / name for name in previous["snapshot"]["files"]]
                if validated_stage_record(
                    root, self._cache_record, stage, previous["key"], full
                ):
                    save_internal_paths(self, stage, full, identity=previous["key"])
        self._validated_stage_records[stage] = stage_record
        return True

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

    def raw_paths(self, build_format: str) -> list[Path]:
        styles = None if build_format == "variable" else self.target_styles
        return cached_raw_paths(self, f"raw-{build_format}", required_styles=styles)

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
        with self._lock:
            self._validated_stage_records.pop(stage, None)
            self._rebuilt_stage_paths[stage] = list(paths)

    def invalidate_variable_base(self, entry: ResolvedCJKBuildEntry) -> None:
        stage = f"{entry.locale_name.lower()}-variable-base"
        self._cjk_bases.pop(stage, None)
        self._fresh_bases.discard(stage)
        self._resolved_bases.discard(stage)
        self.invalidate_recorded_stage(stage)

    def _official_variable(self, entry: ResolvedCJKBuildEntry) -> bool:
        record = self._cjk_bases.get(f"{entry.locale_name.lower()}-variable-base")
        return bool(record and record["key"]["inputs"].get("origin") == "official")

    def _resolved_base_identity(
        self, entry: ResolvedCJKBuildEntry, mode: str
    ) -> dict[str, Any] | None:
        stage = f"{entry.locale_name.lower()}-{mode}-base"
        if stage in self._resolved_bases and (record := self._cjk_bases.get(stage)):
            return record["key"]
        return None

    def _resolved_variable_source_digest(
        self, entry: ResolvedCJKBuildEntry
    ) -> str | None:
        if entry.build_config.source.download is not None and (
            key := self._resolved_base_identity(entry, "variable")
        ):
            return key["inputs"].get("source")
        return None

    def missing_static_styles(
        self, entry: ResolvedCJKBuildEntry, styles: list[str]
    ) -> list[str]:
        """Only extend a locally generated set from the same variable pair."""
        key = cjk_base_identity(
            self.font_config,
            entry,
            "static",
            official_variable=self._official_variable(entry),
            source_digest=self._resolved_variable_source_digest(entry),
        )
        previous = self._cjk_bases.get(key["stage"])
        if not previous or previous["key"] != key or entry.common_options.clean_cache:
            return styles
        config = entry.build_config
        files = previous["snapshot"]["files"]
        missing = []
        for style in styles:
            path = (
                static_base_dir(config)
                / f"{config.naming.static_file_prefix}-{style}.ttf"
            )
            name = relative_cache_path(config.output.dir, path)
            if (
                not path.is_file()
                or not path.stat().st_size
                or path.is_symlink()
                or file_signature(path) != files.get(name)
            ):
                missing.append(style)
        return missing

    def cjk_base(
        self,
        entry: ResolvedCJKBuildEntry,
        styles: list[str] | None = None,
        *,
        rebuilt: bool = False,
        official: bool = False,
        source_path: Path | None = None,
    ) -> bool:
        """Validate or record a base relative to its configured asset directory."""
        self.cache_matches_build()
        config = entry.build_config
        root = config.output.dir
        mode = "static" if styles is not None else "variable"
        stage = f"{entry.locale_name.lower()}-{mode}-base"
        previous = self._cjk_bases.get(stage)
        if not rebuilt and previous:
            official = previous["key"]["inputs"].get("origin") == "official"
        source_digest = None
        if rebuilt and config.source.download is not None:
            if source_path is not None:
                # Managed downloads return a path rooted in the verified digest.
                source_digest = source_path.parent.name
            elif mode == "static":
                source_digest = self._resolved_variable_source_digest(entry)
        key = cjk_base_identity(
            self.font_config,
            entry,
            mode,
            official=official,
            official_variable=self._official_variable(entry),
            source_digest=source_digest,
        )
        if rebuilt and official and styles is not None:
            styles = sorted(
                static_style_names(
                    static_base_dir(config), config.naming.static_file_prefix
                )
            )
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
            snapshot = output_snapshot(root, stage, paths)
            new_files = snapshot["files"]
            if (
                styles is not None
                and not official
                and previous
                and previous["key"] == key
                and isinstance(new_files, dict)
            ):
                snapshot = {"files": {**previous["snapshot"]["files"], **new_files}}
            self._cjk_bases[stage] = {
                "key": key,
                "snapshot": snapshot,
            }
            self._fresh_bases.add(stage)
            self._resolved_bases.add(stage)
            return True
        can_reuse = stage in self._fresh_bases or (
            self.should_use_cache and not entry.common_options.clean_cache
        )
        if styles is not None and previous and previous["key"] == key:
            files = previous["snapshot"]["files"]
            names = [relative_cache_path(root, p) for p in paths]
            if can_reuse and not set(names).issubset(files):
                return False
            previous = {
                "key": key,
                "snapshot": {
                    "files": {name: files[name] for name in names if name in files}
                },
            }
        if (
            can_reuse
            and previous
            and validated_stage_record(
                root, {"stages": {stage: previous}}, stage, key, paths
            )
        ):
            self._resolved_bases.add(stage)
            return True
        self._cjk_bases.pop(stage, None)
        self._resolved_bases.discard(stage)
        self.invalidate_recorded_stage(stage)
        return False

    def stage_cache_identity(
        self, stage: str, *, for_write: bool = False
    ) -> dict[str, Any]:
        official = False
        official_variable = False
        resolved_base = None
        if target := self.plan.cjk_targets.get(stage):
            if for_write and self.plan.cjk_mode is not None:
                resolved_base = self._resolved_base_identity(
                    target.entry, self.plan.cjk_mode
                )
            official_variable = self._official_variable(target.entry)
            name = f"{target.entry.locale_name.lower()}-{self.plan.cjk_mode}-base"
            record = self._cjk_bases.get(name)
            official = bool(
                record and record["key"]["inputs"].get("origin") == "official"
            )
        dependencies = {
            name: self.stage_cache_identity(name)
            for name in self.plan.dependencies(self.font_config, stage)
        }
        return compute_stage_cache_identity(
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

    def write_cache_record(
        self,
        requested_stages: list[str],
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
                    "key": self.stage_cache_identity(stage, for_write=True),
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
