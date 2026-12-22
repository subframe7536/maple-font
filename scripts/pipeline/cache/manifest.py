from __future__ import annotations

import json
import re
import stat
from copy import deepcopy
from pathlib import Path, PureWindowsPath
from typing import Any

from scripts.utils.files import write_json
from scripts.utils.logging import logger

CACHE_FILE_NAME = "build-cache.json"


CJK_BASE_SUFFIXES = ("-static-base", "-variable-base")


def cjk_base_stage(locale_name: str, mode: str) -> str:
    """Return the cache record name for a locale's reusable CJK base."""
    return f"{locale_name.lower()}-{mode}-base"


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
        and all(
            isinstance(t, str) and re.fullmatch(r"-?\d+:\d+", t)
            for t in snapshot["files"].values()
        )
        and all(
            isinstance(f, str)
            and all(part not in ("", ".", "..") for part in f.split("/"))
            and "\\" not in f
            and not Path(f).is_absolute()
            and not PureWindowsPath(f).drive
            and ".." not in Path(f).parts
            for f in snapshot["files"]
        )
    )


def relative_cache_path(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def file_signature(path: Path) -> str:
    """Local cache stamp. Downloads and published assets use content digests."""
    info = path.stat()
    return f"{info.st_mtime_ns}:{info.st_size}"


def output_snapshot(root: Path, stage: str, paths: list[Path]) -> dict[str, object]:
    resolved_root = root.resolve()
    files = {
        path.resolve().relative_to(resolved_root).as_posix(): file_signature(path)
        for path in paths
    }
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


def _covers_styles(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    if previous == current:
        return True
    if previous.get("stage") != current["stage"]:
        return False
    old = dict(previous.get("inputs", {}))
    new = dict(current["inputs"])
    styles = new.get("target_styles")
    if not styles or "target_styles" not in old:
        return False
    available = old["target_styles"]
    if available is not None and (
        not isinstance(available, list) or not set(styles).issubset(available)
    ):
        return False
    old["target_styles"] = styles
    deps = previous.get("dependencies", {})
    return (
        old == new
        and deps.keys() == current["dependencies"].keys()
        and all(_covers_styles(deps[k], v) for k, v in current["dependencies"].items())
    )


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
    if any(path.is_symlink() for path in expected_paths):
        return None
    try:
        expected = {relative_cache_path(root, path): path for path in expected_paths}
    except (OSError, ValueError, RuntimeError):
        return None
    if (
        stage in {"ttf", "ttf-autohint", "otf"}
        and stage_record.get("key") != identity
        and _covers_styles(stage_record.get("key", {}), identity)
    ):
        files = stage_record["snapshot"]["files"]
        names = expected.keys()
        stage_record = {
            "key": identity,
            "snapshot": {"files": {k: files[k] for k in names if k in files}},
        }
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
    if expected.keys() != files.keys():
        logger.info("Cache miss: stage=%s, reason=missing-output", stage)
        return None
    for name, path in expected.items():
        try:
            info = path.stat()
        except (FileNotFoundError, NotADirectoryError):
            logger.info("Cache miss: stage=%s, reason=missing-output", stage)
            return None
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            logger.info("Cache miss: stage=%s, reason=missing-output", stage)
            return None
        if f"{info.st_mtime_ns}:{info.st_size}" != files[name]:
            logger.info("Cache miss: stage=%s, reason=output-changed", stage)
            return None
    logger.info("Cache hit: stage=%s", stage)
    return dict(deepcopy(stage_record))
