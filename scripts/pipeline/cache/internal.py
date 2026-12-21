from __future__ import annotations

import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

from scripts.pipeline.cache.manifest import (
    file_signature,
    read_cache_record,
    validated_stage_record,
    write_cache_record,
)
from scripts.utils.hashing import hash_json

if TYPE_CHECKING:
    from collections.abc import Mapping


class ArtifactSet:
    """One complete output set for one effective stage configuration."""

    def __init__(self, cache_dir: Path, identity: dict[str, Any]) -> None:
        self.stage = identity["stage"]
        self.identity = identity
        self.root = cache_dir / self.stage / hash_json(identity)

    def stamps(self, names: list[str]) -> dict[str, str] | None:
        record = read_cache_record(self.root)
        paths = [self.root / name for name in names]
        if record and validated_stage_record(
            self.root, record, self.stage, self.identity, paths
        ):
            return record["stages"][self.stage]["snapshot"]["files"]
        return None

    def save(self, outputs: Mapping[str, Path]) -> None:
        if not outputs or any(
            path.is_symlink() or not path.is_file() or not path.stat().st_size
            for path in outputs.values()
        ):
            raise FileNotFoundError(f"Incomplete output set: {self.stage}")
        stamps = {name: file_signature(path) for name, path in outputs.items()}
        if self.stamps(list(outputs)) == stamps:
            return

        self.root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".save-", dir=self.root.parent) as directory:
            new = Path(directory) / "new"
            for name, path in outputs.items():
                target = new / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                if (
                    file_signature(target) != stamps[name]
                    or file_signature(path) != stamps[name]
                ):
                    raise OSError(f"Output changed during cache publication: {path}")
            record = {"key": self.identity, "snapshot": {"files": stamps}}
            write_cache_record(new, {"base": {}, "stages": {self.stage: record}})

            # Publish the entire directory, never a partially copied mix. Even an
            # interruption between the renames leaves a safe miss for this key.
            backup = Path(directory) / "previous"
            if self.root.exists():
                self.root.replace(backup)
            try:
                new.replace(self.root)
            except BaseException:
                if backup.exists() and not self.root.exists():
                    backup.replace(self.root)
                raise

    def restore(self, outputs: Mapping[str, Path]) -> bool:
        stamps = self.stamps(list(outputs))
        if not stamps:
            return False

        # Copy and verify every member before touching any destination. Temporary
        # siblings keep publication atomic on the destination's filesystem.
        with ExitStack() as stack:
            workspaces: dict[Path, Path] = {}
            staged: list[tuple[Path, Path]] = []
            for name, target in outputs.items():
                parent = target.parent
                if parent not in workspaces:
                    parent.mkdir(parents=True, exist_ok=True)
                    workspaces[parent] = Path(
                        stack.enter_context(
                            TemporaryDirectory(prefix=".restore-", dir=parent)
                        )
                    )
                temporary = workspaces[parent] / target.name
                try:
                    shutil.copy2(self.root / name, temporary)
                except FileNotFoundError:
                    return False
                if file_signature(temporary) != stamps[name]:
                    return False
                staged.append((temporary, target))
            backups: list[tuple[Path, Path | None]] = []
            try:
                for temporary, target in staged:
                    backup = None
                    if target.exists() or target.is_symlink():
                        backup = temporary.with_suffix(".previous")
                        target.replace(backup)
                    backups.append((target, backup))
                    temporary.replace(target)
            except BaseException:
                for target, backup in reversed(backups):
                    if backup is None:
                        target.unlink(missing_ok=True)
                    else:
                        backup.replace(target)
                raise
        return True


def compilation_files(outputs: Mapping[str, list[Path]]) -> dict[str, Path]:
    if not outputs or any(
        fmt not in {"variable", "ttf", "otf"} or not paths
        for fmt, paths in outputs.items()
    ):
        raise ValueError("Expected a non-empty set of compiler formats and products")
    files = {
        f"{fmt}/{path.name}": path for fmt, paths in outputs.items() for path in paths
    }
    if len(files) != sum(map(len, outputs.values())):
        raise ValueError("Duplicate compiler products")
    return files
