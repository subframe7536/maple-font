from __future__ import annotations

import json
import shutil
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from scripts.cjk.assets import static_base_dir
from scripts.cjk.cache import variable_paths
from scripts.cjk.config import serialize_cjk_build_config
from scripts.pipeline.artifacts import (
    base_cache_identity,
    fea_tree_times,
    file_time,
    module_times,
    package_version_map,
    tree_times,
)
from scripts.pipeline.nerd_fonts import should_use_font_patcher
from scripts.utils.files import write_json
from scripts.utils.logging import TaskName, log_task, logger

if TYPE_CHECKING:
    from collections.abc import Callable

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan

CACHE_FILE_NAME = "build-cache.json"

_CACHE_STAGE_TASKS = {
    "variable": TaskName.VARIABLE,
    "ttf": TaskName.TTF,
    "otf": TaskName.OTF,
    "ttf-autohint": TaskName.TTF_AUTOHINT,
    "woff2": TaskName.WOFF2,
    "nf": TaskName.NERD_FONT,
    "nf-variable": TaskName.NERD_FONT,
}


def cache_record_path(output_root: str | Path) -> Path:
    return Path(output_root) / CACHE_FILE_NAME


def stage_identity(
    build_identity: dict[str, Any],
    stage: str,
    dependencies: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize tuples and numeric keys to their persisted JSON representation."""
    return {
        "stage": stage,
        "inputs": json.loads(json.dumps(build_identity)),
        "dependencies": dependencies or {},
    }


def _valid_identity(name: str, value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"stage", "inputs", "dependencies"}
        and value["stage"] == name
        and isinstance(value["inputs"], dict)
        and isinstance(value["dependencies"], dict)
        and all(_valid_identity(k, v) for k, v in value["dependencies"].items())
    )


def _valid_record(name: str, record: object) -> bool:
    if (
        not isinstance(record, dict)
        or set(record) != {"key", "snapshot"}
        or not _valid_identity(name, record["key"])
    ):
        return False
    snapshot = record["snapshot"]
    return (
        isinstance(snapshot, dict)
        and set(snapshot) == {"files"}
        and isinstance(snapshot["files"], dict)
        and bool(snapshot["files"])
        and all(type(t) is int for t in snapshot["files"].values())
        and all(
            isinstance(f, str)
            and not Path(f).is_absolute()
            and ".." not in Path(f).parts
            for f in snapshot["files"]
        )
    )


def relative_cache_path(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def output_snapshot(root: Path, stage: str, paths: list[Path]) -> dict[str, object]:
    files = {relative_cache_path(root, path): path.stat().st_mtime_ns for path in paths}
    logger.debug("Cache stage: stage=%s, files=%s", stage, len(files))
    return {"files": files}


def read_cache_record(root: Path) -> dict[str, Any] | None:
    path = cache_record_path(root)
    if not path.is_file():
        logger.info("Cache record: path=%s, status=missing", CACHE_FILE_NAME)
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        logger.info("Cache record: path=%s, status=invalid", CACHE_FILE_NAME)
        return None
    if (
        not isinstance(data, dict)
        or set(data) != {"base", "stages"}
        or not isinstance(data["base"], dict)
        or not isinstance(data["stages"], dict)
        or not all(_valid_record(k, v) for k, v in data["stages"].items())
    ):
        logger.info("Cache record: path=%s, status=invalid", CACHE_FILE_NAME)
        return None
    logger.info("Cache record: path=%s, status=found", CACHE_FILE_NAME)
    return data


def write_cache_record(root: Path, record: dict[str, Any]) -> None:
    write_json(cache_record_path(root), record, indent=2, sort_keys=True, atomic=True)


def validated_stage_record(
    root: Path,
    record: dict[str, Any] | None,
    stage: str,
    identity: dict[str, Any],
    expected_paths: list[Path],
) -> dict[str, object] | None:
    """Validate a stage and return an independent copy of its original record."""
    stages = (record or {}).get("stages")
    stage_record = stages.get(stage) if isinstance(stages, dict) else None
    if not isinstance(stage_record, dict):
        logger.info("Cache miss: stage=%s, reason=missing-record", stage)
        return None
    if stage_record.get("key") != identity:
        logger.info("Cache miss: stage=%s, reason=identity-changed", stage)
        return None

    snapshot = stage_record.get("snapshot")
    if not isinstance(snapshot, dict):
        logger.info("Cache miss: stage=%s, reason=invalid-record", stage)
        return None
    files = snapshot.get("files")
    if not isinstance(files, dict) or not all(isinstance(item, str) for item in files):
        logger.info("Cache miss: stage=%s, reason=invalid-record", stage)
        return None
    expected = {relative_cache_path(root, path) for path in expected_paths}
    if expected != set(files):
        logger.info("Cache miss: stage=%s, reason=missing-output", stage)
        return None
    if any(not path.is_file() or path.stat().st_size == 0 for path in expected_paths):
        logger.info("Cache miss: stage=%s, reason=missing-output", stage)
        return None
    if snapshot != output_snapshot(root, stage, expected_paths):
        logger.info("Cache miss: stage=%s, reason=output-time-changed", stage)
        return None
    logger.info("Cache hit: stage=%s", stage)
    return deepcopy(stage_record)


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
        return Path(self.runtime_context.output_root) / ".cache" / stage

    def save_internal(self, stage: str, paths: list[Path]) -> None:
        """Persist only complete private intermediates outside the temporary workspace."""
        root = self.internal_root(stage)
        root.mkdir(parents=True, exist_ok=True)
        copies = []
        for path in paths:
            target = root / path.name
            shutil.copyfile(path, target)
            copies.append(target)
        record = {
            "key": self.stage_cache_identity(stage),
            "snapshot": output_snapshot(root, stage, copies),
        }
        write_cache_record(
            root, {"base": self.current_build_identity(), "stages": {stage: record}}
        )

    def restore_internal(self, stage: str, paths: list[Path]) -> bool:
        root = self.internal_root(stage)
        if not self.should_use_cache or not root.is_dir():
            return False
        copies = [root / path.name for path in paths]
        record = read_cache_record(root)
        if not record or record["base"] != self.current_build_identity():
            return False
        if not validated_stage_record(
            root,
            record,
            stage,
            self.stage_cache_identity(stage),
            copies,
        ):
            return False
        for source, target in zip(copies, paths, strict=True):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        return True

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

    def _nf_asset_identity(self) -> dict[str, object]:
        src_dir = Path(self.runtime_context.src_dir)
        variant = self.font_config.get_nf_variant()
        asset = variant.base_path(src_dir)
        base_assets = {asset.name: file_time(asset) if asset.is_file() else "missing"}
        use_patcher = should_use_font_patcher(self.font_config)
        patcher_script = src_dir.parent / "FontPatcher" / "font-patcher"
        return {
            "variant": variant.symbol,
            "use_font_patcher": use_patcher,
            "base_assets": base_assets,
            "font_patcher": (
                file_time(patcher_script)
                if use_patcher and patcher_script.is_file()
                else None
            ),
            "transforms": module_times(
                ("font_ops/nerd_font.py", "pipeline/nerd_fonts.py")
            ),
        }

    def _cjk_base_identity(
        self, entry: ResolvedCJKBuildEntry, mode: str
    ) -> dict[str, Any]:
        config = entry.build_config
        source = Path(config.source.path)
        inputs: dict[str, object] = {
            "entry": serialize_cjk_build_config(config),
            "naming": asdict(config.naming),
            "version": self.font_config.version_str,
            "beta": self.font_config.beta,
            "freeze": self.font_config.freeze_config_str,
            "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
            "root": str(config.output.dir.resolve()),
            "source": tree_times(source) if source.is_dir() else file_time(source),
            "feature_font": {
                str(config.feature_font_path): file_time(config.feature_font_path)
            },
            "transforms": module_times(
                (
                    "cjk/builder.py",
                    "cjk/source.py",
                    "cjk/masters.py",
                    "cjk/variable.py",
                    "cjk/instances.py",
                    "cjk/postprocess.py",
                    "cjk/outlines.py",
                    "font_ops/names.py",
                )
            ),
            "versions": package_version_map(("fontTools",)),
        }
        if mode == "static":
            inputs["variables"] = {
                path.name: file_time(path) for path in variable_paths(config)
            }
        return stage_identity(inputs, f"{entry.locale_name.lower()}-{mode}-base")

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
        key = self._cjk_base_identity(
            entry, "static" if styles is not None else "variable"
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

    def _cjk_feature_identity(self) -> dict[str, object]:
        source_dir = Path(self.runtime_context.src_dir)
        if self.font_config.apply_fea_file:
            return {
                "mode": "file",
                "regular": fea_tree_times(
                    Path(self.runtime_context.feature_file_path(False, True)),
                    source_dir,
                ),
                "italic": fea_tree_times(
                    Path(self.runtime_context.feature_file_path(True, True)),
                    source_dir,
                ),
            }

        return {"mode": "generated"}

    def stage_cache_identity(
        self,
        stage: str,
        cjk_targets: list[tuple[str, ResolvedCJKBuildEntry, str]] | None = None,
    ) -> dict[str, Any]:
        record = self.build_record
        dependencies = {
            name: self.stage_cache_identity(name, cjk_targets)
            for name in self.plan.dependencies(self.font_config, stage, cjk_targets)
        }
        target_styles = (
            list(self.target_styles) if self.target_styles is not None else None
        )
        if stage in {"variable", "ttf", "otf"}:
            inputs: dict[str, object] = {
                "target_styles": target_styles,
            }
            if stage == "variable":
                inputs["target_styles"] = None
        elif stage == "ttf-autohint":
            inputs = {
                "ttfautohint_param": self.font_config.ttfautohint_param,
                "target_styles": target_styles,
                "transforms": module_times(
                    ("font_ops/hinting.py", "pipeline/derived.py")
                ),
                "versions": package_version_map(("ttfautohint-py",)),
            }
        elif stage == "woff2":
            inputs = {
                "target_styles": target_styles,
                "transforms": module_times(
                    ("font_ops/conversion.py", "pipeline/derived.py")
                ),
                "versions": package_version_map(("fontTools", "brotli")),
            }
        elif stage == "nf":
            inputs = {
                "nerd_font": record.get("nerd_font"),
                "target_styles": target_styles,
                "assets": self._nf_asset_identity(),
            }
        elif stage == "nf-variable":
            inputs = {
                "nerd_font": record.get("nerd_font"),
                "assets": self._nf_asset_identity(),
            }
        elif self.plan.cjk_mode and (
            cjk_targets is None
            or stage in {target_stage for target_stage, _entry, _locale in cjk_targets}
        ):
            cjk_target = (
                next(
                    (
                        (entry, output_locale)
                        for target_stage, entry, output_locale in cjk_targets
                        if target_stage == stage
                    ),
                    None,
                )
                if cjk_targets
                else None
            )
            if cjk_target is not None:
                entry, output_locale = cjk_target
                config = entry.build_config
                assets = (
                    variable_paths(config)
                    if self.plan.cjk_mode == "variable"
                    else tuple(sorted(static_base_dir(config).glob("*.ttf")))
                )
                include_nf = output_locale.startswith(
                    f"{self.font_config.get_nf_variant().directory_name}-"
                )
                base = self._cjk_base_identity(entry, self.plan.cjk_mode)
                dependencies[base["stage"]] = base
                inputs = {
                    "common_options": entry.common_options.to_dict(),
                    "output_locale": output_locale,
                    "cjk_format": self.plan.cjk_mode,
                    "target_styles": (
                        target_styles if self.plan.cjk_mode == "static" else None
                    ),
                    "ttfautohint_param": self.font_config.ttfautohint_param
                    if self.plan.cjk_mode == "static"
                    and entry.common_options.use_hinted
                    else None,
                    "bases": {
                        path.name: file_time(path) if path.is_file() else "missing"
                        for path in assets
                    },
                    "nf_assets": self._nf_asset_identity() if include_nf else None,
                    "nf_config": record.get("nerd_font") if include_nf else None,
                    "features": self._cjk_feature_identity(),
                    "transforms": module_times(
                        (
                            "cjk/static.py",
                            "cjk/variable.py",
                            "pipeline/cjk_outputs.py",
                            "font_ops/merge.py",
                            "cjk/postprocess.py",
                            "cjk/instances.py",
                        )
                    ),
                }
            else:
                inputs = {"record": record}
        else:
            inputs = {"record": record}
        return stage_identity(inputs, stage, dependencies)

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
