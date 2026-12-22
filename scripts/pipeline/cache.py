"""Build cache that works like make: an output is reusable when it was made with
the same config and is newer than everything it was made from.

It is meant for one person rebuilding on one machine, so file modification times
are trusted and file contents are never hashed.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.pipeline.outputs import OUT
from scripts.utils.files import is_fresh, newest_mtime, write_json

if TYPE_CHECKING:
    from collections.abc import Mapping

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
    "font_ops/transform",
    "pipeline/compile.py",
    "config/normalize.py",
)


class Cache:
    def __init__(self, cfg: ResolvedConfig) -> None:
        self.enabled = cfg.cache
        self.save_compiles = cfg.cache and not cfg.cleanup
        self.keys: dict[str, str] = self._load() if self.enabled else {}
        self._code_mtime = newest_mtime([_SCRIPTS])
        self._compile_code_mtime = newest_mtime(_SCRIPTS / n for n in _COMPILE_CODE)

    @staticmethod
    def _load() -> dict[str, str]:
        try:
            record = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        keys = record.get("keys") if isinstance(record, dict) else None
        return keys if isinstance(keys, dict) else {}

    def valid(self, name: str, key: str, files: list[Path], inputs: list[Path]) -> bool:
        if not self.enabled or self.keys.get(name) != key:
            return False
        return is_fresh(files, inputs, self._code_mtime)

    def record(self, name: str, key: str) -> None:
        self.keys[name] = key

    def save(self) -> None:
        write_json(CACHE_FILE, {"keys": self.keys}, indent=2, atomic=True)

    # Raw gftools output is kept separately so changing only post-processing
    # does not recompile.
    def restore_compile(
        self, key: str, products: Mapping[str, list[Path]], inputs: list[Path]
    ) -> bool:
        if not self.enabled:
            return False
        cached = COMPILE_CACHE / key
        pairs = [
            (cached / fmt / path.name, path)
            for fmt, paths in products.items()
            for path in paths
        ]
        if not is_fresh(
            [source for source, _ in pairs], inputs, self._compile_code_mtime
        ):
            return False
        for source, target in pairs:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        return True

    def save_compile(self, key: str, products: Mapping[str, list[Path]]) -> None:
        if not self.save_compiles:
            return
        staging = COMPILE_CACHE / f".{key}.tmp"
        shutil.rmtree(staging, ignore_errors=True)
        for fmt, paths in products.items():
            (staging / fmt).mkdir(parents=True, exist_ok=True)
            for path in paths:
                shutil.copy2(path, staging / fmt / path.name)
        target = COMPILE_CACHE / key
        shutil.rmtree(target, ignore_errors=True)
        staging.replace(target)
