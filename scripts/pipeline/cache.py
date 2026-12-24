"""Build caches that work like make: something is reusable when it was made with
the same config and is newer than everything it was made from.

They are meant for one person rebuilding on one machine, so file modification
times are trusted and file contents are never hashed.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import time
from os import getpid
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.cjk.cache import CJKDigestMemo
from scripts.pipeline.paths import CACHE, OUT
from scripts.utils.files import atomic_output, is_fresh, newest_mtime, write_json

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from scripts.config.base import ResolvedConfig

CACHE_FILE = OUT / "build-cache.json"
COMPILE_CACHE = CACHE / "gftools"
INSTANCE_UFO_CACHE = CACHE / "instance-ufos"

_SCRIPTS = Path(__file__).resolve().parents[1]
# Code that decides what gftools produces. Changing the rest only needs the
# compiled fonts post-processed again, not compiled again.
_COMPILE_CODE = (
    "feature",
    "font_ops/designspace.py",
    "font_ops/fonttools.py",
    "font_ops/metrics.py",
    "font_ops/transform",
    "pipeline/compiler",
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


def _all_regular_nonempty(files: Iterable[Path]) -> bool:
    found = False
    for path in files:
        try:
            info = path.lstat()
        except OSError:
            return False
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            return False
        found = True
    return found


def _drop_matching(
    keys: dict[str, str],
    files: dict[str, list[str]],
    names: Iterable[str],
    prefixes: Iterable[str],
) -> bool:
    name_set = set(names)
    prefix_tuple = tuple(prefixes)
    removed = False
    for key in tuple(keys):
        if key in name_set or (prefix_tuple and key.startswith(prefix_tuple)):
            del keys[key]
            removed = True
    for key in tuple(files):
        if key in name_set or (prefix_tuple and key.startswith(prefix_tuple)):
            del files[key]
            removed = True
    return removed


class BuildCache:
    """Which outputs were built with which config, remembered between runs."""

    def __init__(self, cfg: ResolvedConfig) -> None:
        self.enabled = cfg.cache
        self.keys, self.files = self.load_state() if self.enabled else ({}, {})
        self._code_mtime = newest_mtime([_SCRIPTS]) if self.enabled else 0
        self.memo = CJKDigestMemo()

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
    def invalidate_records_on_disk(
        names: Iterable[str], *, prefixes: Iterable[str] = ()
    ) -> bool:
        """Atomically drop matching cache records from ``CACHE_FILE`` if present."""
        if not CACHE_FILE.is_file():
            return False
        keys, files = BuildCache.load_state()
        if not _drop_matching(keys, files, names, prefixes):
            return False
        BuildCache.save_state(keys, files)
        return True

    @staticmethod
    def invalidate_paths(target_paths: Iterable[Path]) -> list[str]:
        """Atomically drop cache records whose recorded files intersect ``target_paths``."""
        targets = {
            normalize_cache_path(relative_output_path(path)) for path in target_paths
        }
        if not targets:
            return []
        keys, files = BuildCache.load_state()
        invalidated: list[str] = []
        for name, recorded in list(files.items()):
            if {normalize_cache_path(path) for path in recorded} & targets:
                invalidated.append(name)
                keys.pop(name, None)
                files.pop(name, None)
        if invalidated:
            BuildCache.save_state(keys, files)
        return invalidated

    def is_valid(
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

    def has_valid(self, name: str, key: str, files: Iterable[Path]) -> bool:
        """True when ``name`` matches ``key`` and every recorded file exists with content."""
        if not self.enabled or self.keys.get(name) != key:
            return False
        recorded = self.files.get(name)
        if not recorded:
            return False
        file_list = list(files)
        expected = {
            normalize_cache_path(relative_output_path(path)) for path in file_list
        }
        if expected != {normalize_cache_path(path) for path in recorded}:
            return False
        return _all_regular_nonempty(file_list)

    def record(self, name: str, key: str, files: Iterable[Path] | None = None) -> None:
        self.keys[name] = key
        if files is not None:
            self.files[name] = [relative_output_path(path) for path in files]
        else:
            self.files.pop(name, None)

    def persist_records(
        self,
        records: Mapping[str, str],
        files: Mapping[str, Iterable[Path]],
    ) -> None:
        """Record completed upstream artifacts and persist immediately."""
        for name, key in records.items():
            self.record(name, key, files.get(name))
        self.save()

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
        if _drop_matching(self.keys, self.files, names, ()):
            self.save()

    def invalidate_records(
        self, names: Iterable[str], *, prefixes: Iterable[str] = ()
    ) -> None:
        """Drop matching records from memory and disk before overwriting files."""
        if _drop_matching(self.keys, self.files, names, prefixes):
            self.save()
            return
        BuildCache.invalidate_records_on_disk(names, prefixes=prefixes)

    def save(self) -> None:
        self.save_state(self.keys, self.files)


class CompileCache:
    """Raw gftools output, kept so that changing only post-processing does not recompile."""

    def __init__(self, cfg: ResolvedConfig) -> None:
        self.enabled = cfg.cache
        self.code_mtime = (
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
            self.code_mtime,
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


def _parse_ninja_log(path: Path) -> tuple[str, dict[str, str]] | None:
    """Return ``(header, {output_path: command_hash})`` from a ninja log file."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if not lines or not lines[0].startswith("# ninja log "):
        return None
    hashes: dict[str, str] = {}
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) == 5 and parts[4]:
            hashes[parts[3].replace("\\", "/")] = parts[4]
    return lines[0], hashes


def _read_instance_meta(path: Path) -> tuple[str, str, str] | None:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    header = record.get("header")
    inst_key = record.get("key")
    command_hash = record.get("command_hash")
    if (
        isinstance(header, str)
        and header.startswith("# ninja log ")
        and isinstance(inst_key, str)
        and isinstance(command_hash, str)
        and command_hash
    ):
        return header, inst_key, command_hash
    return None


class InstanceUfoCache:
    """Instantiated UFO JSON files reused across gftools runs for unchanged sources."""

    def __init__(self, cfg: ResolvedConfig, *, code_mtime: int | None = None) -> None:
        self.enabled = cfg.cache
        if not self.enabled:
            self.code_mtime = 0
        elif code_mtime is not None:
            self.code_mtime = code_mtime
        else:
            self.code_mtime = newest_mtime(_SCRIPTS / name for name in _COMPILE_CODE)

    def restore(
        self,
        key: str,
        target_dir: Path,
        static_names: Mapping[str, str],
        inputs: list[Path],
        *,
        min_mtime_ns: int,
        ninja_log_path: Path,
        inputs_mtime: int | None = None,
    ) -> set[str]:
        """Restore fresh cached instance UFO JSONs and matching ninja log entries.

        Returns the set of ``static_names`` keys restored.
        """
        if not self.enabled or not static_names:
            return set()
        resolved_inputs_mtime = (
            newest_mtime(inputs) if inputs_mtime is None else inputs_mtime
        )
        cache_dir = INSTANCE_UFO_CACHE / key
        restored: set[str] = set()
        log_header: str | None = None
        log_lines: list[str] = []
        # Strictly newer than the freshly staged designspaces without altering the
        # cached file's own mtime (so copy2 + utime preserves honest freshness checks).
        touch_ns = max(time.time_ns(), min_mtime_ns + 1_000_000)

        for inst_key, basename in static_names.items():
            cached_ufo = cache_dir / f"{basename}.ufo.json"
            meta_path = cache_dir / f"{basename}.ninja.json"
            if not is_fresh(
                [cached_ufo, meta_path],
                inputs,
                self.code_mtime,
                inputs_mtime=resolved_inputs_mtime,
            ):
                continue
            meta = _read_instance_meta(meta_path)
            if meta is None:
                continue
            header, recorded_key, command_hash = meta
            if recorded_key != inst_key:
                continue
            if log_header is None:
                log_header = header
            elif header != log_header:
                continue

            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / f"{inst_key}.ufo.json"
            shutil.copy2(cached_ufo, target)
            os.utime(target, ns=(touch_ns, touch_ns))
            mtime_ns = target.stat().st_mtime_ns
            log_lines.append(
                f"0\t0\t{mtime_ns}\tinstance_ufos/{inst_key}.ufo.json\t{command_hash}"
            )
            restored.add(inst_key)

        if log_header is not None and log_lines:
            with atomic_output(ninja_log_path) as temporary:
                temporary.write_text(
                    "\n".join([log_header, *log_lines]) + "\n", encoding="utf-8"
                )
        return restored

    def save(
        self,
        key: str,
        source_dir: Path,
        static_names: Mapping[str, str],
        *,
        ninja_log_path: Path,
    ) -> None:
        """Persist newly instantiated UFO JSONs and their ninja log command hashes."""
        if not self.enabled or not static_names:
            return
        parsed = _parse_ninja_log(ninja_log_path)
        if parsed is None:
            return
        header, hashes = parsed
        cache_dir = INSTANCE_UFO_CACHE / key
        for inst_key, basename in static_names.items():
            source = source_dir / f"{inst_key}.ufo.json"
            command_hash = hashes.get(f"instance_ufos/{inst_key}.ufo.json")
            if not source.is_file() or source.stat().st_size == 0 or not command_hash:
                continue
            cached_ufo = cache_dir / f"{basename}.ufo.json"
            with atomic_output(cached_ufo) as temporary:
                shutil.copy2(source, temporary)
            write_json(
                cache_dir / f"{basename}.ninja.json",
                {"header": header, "key": inst_key, "command_hash": command_hash},
                indent=2,
                atomic=True,
            )
