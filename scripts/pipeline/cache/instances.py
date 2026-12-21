from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from scripts.pipeline.cache.manifest import (
    output_snapshot,
    read_cache_record,
    stage_identity,
    validated_stage_record,
    write_cache_record,
)

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class InstanceCache:
    root: Path
    inputs: dict[str, Any]

    def open(self, style: str, args: str) -> InstanceStore:
        root = self.root / style
        base = {**self.inputs, "instantiate_args": args}
        if isinstance(base.get("sources"), dict) and style in {"regular", "italic"}:
            if style in base["sources"]:
                base["sources"] = {style: base["sources"][style]}
            features = base.get("features")
            if isinstance(features, dict) and features.get("mode") == "file":
                base["features"] = {"mode": "file", style: features.get(style)}
        record = read_cache_record(root)
        if not record or record["base"] != base:
            record = {"base": base, "stages": {}}
        return InstanceStore(root, record)


@dataclass
class InstanceStore:
    """One writer per source branch; retain other styles on subset builds."""

    root: Path
    record: dict[str, Any]

    def restore(self, target: Path) -> bool:
        name = target.name
        source = self.root / name
        if name not in self.record["stages"] or not validated_stage_record(
            self.root, self.record, name, stage_identity({}, name), [source]
        ):
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return True

    def save(self, paths: list[Path]) -> None:
        if not paths:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        for path in paths:
            target = self.root / path.name
            temporary = self.root / (
                f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            try:
                shutil.copyfile(path, temporary)
                temporary.replace(target)
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
            self.record["stages"][path.name] = {
                "key": stage_identity({}, path.name),
                "snapshot": output_snapshot(self.root, path.name, [target]),
            }
        write_cache_record(self.root, self.record)
