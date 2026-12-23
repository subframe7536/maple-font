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

from scripts.pipeline.outputs import OUT
from scripts.utils.files import is_fresh, newest_mtime, write_json

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from scripts.config.base import ResolvedConfig

CACHE_FILE = OUT / "build-cache.json"
COMPILE_CACHE = OUT / ".cache" / "gftools"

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
        self._code_mtime = newest_mtime([_SCRIPTS])

    @staticmethod
    def load_keys() -> dict[str, str]:
        try:
            record = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        keys = record.get("keys") if isinstance(record, dict) else None
        return keys if isinstance(keys, dict) else {}

    def valid(self, name: str, key: str, files: list[Path], inputs: list[Path]) -> bool:
        """True when ``name`` was built with ``key`` and its files are newer than the inputs and the code."""
        if not self.enabled or self.keys.get(name) != key:
            return False
        return is_fresh(files, inputs, self._code_mtime)

    def record(self, name: str, key: str) -> None:
        self.keys[name] = key

    def replace_group(self, name: str, records: Mapping[str, str]) -> None:
        """Replace one output's per-unit records, dropping obsolete units."""
        prefix = f"{name}:"
        self.keys.pop(name, None)
        for key in tuple(self.keys):
            if key.startswith(prefix):
                del self.keys[key]
        self.keys.update(records)

    def invalidate(self, names: Iterable[str]) -> None:
        """Drop recorded keys for outputs about to be overwritten, and persist."""
        if not self.enabled:
            return
        removed = False
        for name in names:
            if name in self.keys:
                del self.keys[name]
                removed = True
        if removed:
            self.save()

    def save(self) -> None:
        write_json(CACHE_FILE, {"keys": self.keys}, indent=2, atomic=True)


class CompileCache:
    """Raw gftools output, kept so that changing only post-processing does not recompile."""

    def __init__(self, cfg: ResolvedConfig) -> None:
        self.enabled = cfg.cache
        self._code_mtime = newest_mtime(_SCRIPTS / name for name in _COMPILE_CODE)

    def restore(
        self, key: str, products: Mapping[str, list[Path]], inputs: list[Path]
    ) -> bool:
        """Copy the cached products back when they are newer than the inputs."""
        if not self.enabled:
            return False
        pairs = [
            (COMPILE_CACHE / key / fmt / path.name, path)
            for fmt, paths in products.items()
            for path in paths
        ]
        if not is_fresh([cached for cached, _ in pairs], inputs, self._code_mtime):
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
