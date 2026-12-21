from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.pipeline.cache.identity import compilation_identity
from scripts.pipeline.cache.manifest import (
    CACHE_FILE_NAME,
    output_snapshot,
    read_cache_record,
    validated_stage_record,
    write_cache_record,
)

if TYPE_CHECKING:
    from scripts.pipeline.cache.tracker import StageCacheTracker


def internal_stage_root(tracker: StageCacheTracker, stage: str) -> Path:
    return Path(tracker.runtime_context.output_root) / ".cache" / stage


def _internal_base(tracker: StageCacheTracker, stage: str) -> dict[str, object]:
    base = tracker.current_build_identity()
    return compilation_identity(base) if stage.startswith("raw-") else base


def save_internal_paths(
    tracker: StageCacheTracker,
    stage: str,
    paths: list[Path],
    *,
    identity: dict[str, Any] | None = None,
) -> None:
    """Persist complete private intermediates outside the temporary workspace."""
    root = internal_stage_root(tracker, stage)
    root.mkdir(parents=True, exist_ok=True)
    copies = []
    for path in paths:
        target = root / path.name
        tmp_target = root / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            shutil.copyfile(path, tmp_target)
            tmp_target.replace(target)
        except BaseException:
            tmp_target.unlink(missing_ok=True)
            raise
        copies.append(target)
    record = {
        "key": identity or tracker.stage_cache_identity(stage),
        "snapshot": output_snapshot(root, stage, copies),
    }
    copied = set(copies)
    for old in root.iterdir():
        if old.is_file() and old.name != CACHE_FILE_NAME and old not in copied:
            old.unlink()
    write_cache_record(
        root, {"base": _internal_base(tracker, stage), "stages": {stage: record}}
    )


def restore_internal_paths(
    tracker: StageCacheTracker, stage: str, paths: list[Path]
) -> bool:
    root = internal_stage_root(tracker, stage)
    if not tracker.should_use_cache or not root.is_dir():
        return False
    copies = [root / path.name for path in paths]
    record = read_cache_record(root)
    if not record or record["base"] != _internal_base(tracker, stage):
        return False
    if not validated_stage_record(
        root,
        record,
        stage,
        tracker.stage_cache_identity(stage),
        copies,
    ):
        return False
    for source, target in zip(copies, paths, strict=True):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return True


def save_internal_dir(
    tracker: StageCacheTracker,
    stage: str,
    source_dir: Path,
    pattern: str = "*.ttf",
) -> None:
    """Persist all matching intermediate files from source_dir into .cache/<stage>."""
    paths = sorted(source_dir.glob(pattern))
    if not paths:
        return
    save_internal_paths(tracker, stage, paths)


def _matches_raw_key(
    recorded_key: object,
    expected_key: dict[str, Any],
    stage: str,
    required_styles: list[str] | None,
) -> bool:
    if recorded_key == expected_key:
        return True
    if not isinstance(recorded_key, dict) or not required_styles:
        return False
    rec_inputs = recorded_key.get("inputs", {})
    exp_inputs = expected_key.get("inputs", {})
    rec_styles = rec_inputs.get("target_styles")
    styles_cover_request = rec_styles is None or (
        isinstance(rec_styles, list) and set(required_styles).issubset(rec_styles)
    )
    return (
        recorded_key.get("stage") == stage
        and recorded_key.get("dependencies") == expected_key.get("dependencies")
        and styles_cover_request
        and {k: v for k, v in rec_inputs.items() if k != "target_styles"}
        == {k: v for k, v in exp_inputs.items() if k != "target_styles"}
    )


def cached_raw_paths(
    tracker: StageCacheTracker,
    stage: str,
    *,
    required_styles: list[str] | None = None,
) -> list[Path]:
    """Select validated raw files before source preparation resets the workspace."""
    root = internal_stage_root(tracker, stage)
    if not tracker.should_use_cache or not root.is_dir():
        return []
    record = read_cache_record(root)
    if not record or record["base"] != _internal_base(tracker, stage):
        return []
    stage_record = record["stages"].get(stage)
    if not isinstance(stage_record, dict):
        return []
    files = stage_record.get("snapshot", {}).get("files")
    if not isinstance(files, dict) or not files:
        return []
    if not _matches_raw_key(
        stage_record.get("key"),
        tracker.stage_cache_identity(stage),
        stage,
        required_styles,
    ):
        return []

    cached_files = [root / Path(rel).name for rel in sorted(files)]
    if any(
        p.is_symlink() or not p.is_file() or p.stat().st_size == 0 for p in cached_files
    ):
        return []
    if stage_record.get("snapshot") != output_snapshot(root, stage, cached_files):
        return []

    if required_styles:
        selected: list[Path] = []
        for style in required_styles:
            match = next(
                (p for p in cached_files if p.stem.endswith(f"-{style}")),
                None,
            )
            if match is None:
                return []
            selected.append(match)
        return selected
    return cached_files
