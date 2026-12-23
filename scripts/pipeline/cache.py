"""Build caches that work like make: something is reusable when it was made with
the same config and is newer than everything it was made from.

They are meant for one person rebuilding on one machine, so file modification
times are trusted and file contents are never hashed.
"""

from __future__ import annotations

import json
import shutil
from os import getpid
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.outputs import CACHE, OUT
from scripts.utils.files import is_fresh, newest_mtime, write_json

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from scripts.config.base import ResolvedConfig

CACHE_FILE = OUT / "build-cache.json"
COMPILE_CACHE = CACHE / "gftools"

_SCRIPTS = Path(__file__).resolve().parents[1]
# Code that decides what gftools produces. Changing the rest only needs the
# compiled fonts post-processed again, not compiled again.
_COMPILE_CODE = (
    "feature",
    "font_ops/designspace.py",
    "font_ops/fonttools.py",
    "font_ops/metrics.py",
    "font_ops/transform",
    "pipeline/compile.py",
    "pipeline/builder.py",
    "config/normalize.py",
)


def normalize_cache_path(path: str | Path) -> str:
    """Normalize a cache path for case-insensitive filesystem comparison."""
    return Path(path).as_posix().casefold()


def relative_output_path(path: Path) -> str:
    """Return ``path`` relative to ``OUT`` in POSIX form when possible."""
    try:
        return path.relative_to(OUT).as_posix()
    except ValueError:
        return path.as_posix()


class Cache:
    """Which outputs were built with which config, remembered between runs."""

    def __init__(self, cfg: ResolvedConfig) -> None:
        self.enabled = cfg.cache
        self.keys, self.files = self.load_state() if self.enabled else ({}, {})
        self._code_mtime = newest_mtime([_SCRIPTS]) if self.enabled else 0

    @staticmethod
    def load_keys() -> dict[str, str]:
        return Cache.load_state()[0]

    @staticmethod
    def load_state() -> tuple[dict[str, str], dict[str, list[str]]]:
        try:
            record = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}, {}
        if not isinstance(record, dict):
            return {}, {}
        raw_keys = record.get("keys")
        keys = (
            {str(k): str(v) for k, v in raw_keys.items()}
            if isinstance(raw_keys, dict)
            else {}
        )
        raw_files = record.get("files")
        files = (
            {
                str(k): [str(p) for p in v]
                for k, v in raw_files.items()
                if isinstance(v, list)
            }
            if isinstance(raw_files, dict)
            else {}
        )
        return keys, files

    @staticmethod
    def save_state(keys: Mapping[str, str], files: Mapping[str, list[str]]) -> None:
        write_json(
            CACHE_FILE,
            {"keys": dict(keys), "files": dict(files)},
            indent=2,
            atomic=True,
        )

    @staticmethod
    def invalidate_paths(target_paths: Iterable[Path]) -> list[str]:
        """Atomically drop cache records whose recorded files intersect ``target_paths``."""
        targets = {
            normalize_cache_path(relative_output_path(path)) for path in target_paths
        }
        if not targets:
            return []
        keys, files = Cache.load_state()
        invalidated: list[str] = []
        for name, recorded in list(files.items()):
            if {normalize_cache_path(path) for path in recorded} & targets:
                invalidated.append(name)
                keys.pop(name, None)
                files.pop(name, None)
        if invalidated:
            Cache.save_state(keys, files)
        return invalidated

    def valid(
        self,
        name: str,
        key: str,
        files: list[Path],
        inputs: list[Path],
        inputs_mtime: int | None = None,
    ) -> bool:
        """True when ``name`` was built with ``key`` and its files are newer than the inputs and the code."""
        if not self.enabled or self.keys.get(name) != key:
            return False
        recorded = self.files.get(name)
        if not recorded:
            return False
        expected = {normalize_cache_path(relative_output_path(path)) for path in files}
        if expected != {normalize_cache_path(path) for path in recorded}:
            return False
        return is_fresh(files, inputs, self._code_mtime, inputs_mtime=inputs_mtime)

    def record(self, name: str, key: str, files: Iterable[Path] | None = None) -> None:
        self.keys[name] = key
        if files is not None:
            self.files[name] = [relative_output_path(path) for path in files]
        else:
            self.files.pop(name, None)

    def replace_group(
        self,
        name: str,
        records: Mapping[str, str],
        files: Mapping[str, Iterable[Path]] | None = None,
    ) -> None:
        """Replace one output's per-unit records, dropping obsolete units."""
        prefix = f"{name}:"
        self.keys.pop(name, None)
        self.files.pop(name, None)
        for key in tuple(self.keys):
            if key.startswith(prefix):
                del self.keys[key]
        for key in tuple(self.files):
            if key.startswith(prefix):
                del self.files[key]
        self.keys.update(records)
        if files is not None:
            for record_name, paths in files.items():
                self.files[record_name] = [relative_output_path(path) for path in paths]

    def invalidate(self, names: Iterable[str]) -> None:
        """Drop recorded keys for outputs about to be overwritten, and persist."""
        if not self.enabled:
            return
        removed = False
        for name in names:
            if name in self.keys:
                del self.keys[name]
                removed = True
            if name in self.files:
                del self.files[name]
                removed = True
        if removed:
            self.save()

    def save(self) -> None:
        self.save_state(self.keys, self.files)


class CompileCache:
    """Raw gftools output, kept so that changing only post-processing does not recompile."""

    def __init__(self, cfg: ResolvedConfig) -> None:
        self.enabled = cfg.cache
        self._code_mtime = (
            newest_mtime(_SCRIPTS / name for name in _COMPILE_CODE)
            if self.enabled
            else 0
        )

    def restore(
        self,
        key: str,
        products: Mapping[str, list[Path]],
        inputs: list[Path],
        *,
        inputs_mtime: int | None = None,
    ) -> bool:
        """Copy the cached products back when they are newer than the inputs."""
        if not self.enabled:
            return False
        pairs = [
            (COMPILE_CACHE / key / fmt / path.name, path)
            for fmt, paths in products.items()
            for path in paths
        ]
        if not is_fresh(
            [cached for cached, _ in pairs],
            inputs,
            self._code_mtime,
            inputs_mtime=inputs_mtime,
        ):
            return False
        for cached, target in pairs:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached, target)
        return True

    def save(self, key: str, products: Mapping[str, list[Path]]) -> None:
        if not self.enabled:
            return
        staging = COMPILE_CACHE / f".{key}.{getpid()}.tmp"
        shutil.rmtree(staging, ignore_errors=True)
        for fmt, paths in products.items():
            (staging / fmt).mkdir(parents=True, exist_ok=True)
            for path in paths:
                shutil.copy2(path, staging / fmt / path.name)
        target = COMPILE_CACHE / key
        backup = COMPILE_CACHE / f".{key}.{getpid()}.old"
        shutil.rmtree(backup, ignore_errors=True)
        if target.exists():
            target.replace(backup)
        try:
            staging.replace(target)
        except BaseException:
            if backup.exists() and not target.exists():
                backup.replace(target)
            raise
        finally:
            shutil.rmtree(backup, ignore_errors=True)
