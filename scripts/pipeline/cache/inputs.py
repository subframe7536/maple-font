from __future__ import annotations

import hashlib
import importlib.metadata
from fnmatch import fnmatchcase
from functools import cache
from os import scandir
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.feaLib.lexer import Lexer

from scripts.config.normalize import normalize_feature_freeze
from scripts.pipeline.cache.manifest import file_signature
from scripts.utils.hashing import hash_file, hash_json

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
# Source areas that shape the compiled binaries, and those that only post-process
# them. Directories are hashed recursively, so adding or renaming a module inside
# them never silently leaves the cache stale.
COMPILE_LOGIC: tuple[str, ...] = (
    "feature",
    "font_ops/designspace.py",
    "font_ops/fonttools.py",
    "font_ops/transform",
    "pipeline/compiler.py",
    "pipeline/sources.py",
    "config/normalize.py",
)
POSTPROCESS_LOGIC: tuple[str, ...] = ("pipeline/base.py", "font_ops")
_COMPILER_PACKAGES: tuple[str, ...] = (
    "fontmake",
    "fontTools",
    "gftools",
    "ninja",
    "skia-pathops",
    "ufo2ft",
)


def _package_version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "missing"


def package_version_map(packages: tuple[str, ...]) -> dict[str, str]:
    return {package: _package_version(package) for package in packages}


def file_time(path: Path) -> str | None:
    try:
        return file_signature(path)
    except FileNotFoundError:
        return None


def tree_times(root: Path, pattern: str = "*") -> str | None:
    """Fingerprint sorted relative names and local metadata without opening glyphs."""
    if not root.is_dir():
        return None
    stamps: dict[str, str] = {}
    pending = [(str(root), "")]
    while pending:
        directory, prefix = pending.pop()
        with scandir(directory) as entries:
            for entry in entries:
                name = prefix + entry.name
                if entry.is_dir(follow_symlinks=False):
                    pending.append((entry.path, name + "/"))
                elif fnmatchcase(entry.name, pattern) and entry.is_file():
                    info = entry.stat()
                    stamps[name] = f"{info.st_mtime_ns}:{info.st_size}"
    return hash_json(stamps)


@cache
def logic_digest(*relative_paths: str) -> str:
    """Hash the contents of build logic files or directories under ``scripts/``."""
    hasher = hashlib.sha256()
    for name in sorted(relative_paths):
        root = _SCRIPTS_DIR / name
        if not root.exists():
            raise FileNotFoundError(f"Unknown build logic path: scripts/{name}")
        files = sorted(root.rglob("*.py")) if root.is_dir() else [root]
        for path in files:
            hasher.update(path.relative_to(_SCRIPTS_DIR).as_posix().encode())
            hasher.update(bytes.fromhex(hash_file(path)))
    return hasher.hexdigest()


def fea_tree_times(entry_path: Path, root: Path) -> dict[str, str | None]:
    times: dict[str, str | None] = {}
    visited: set[Path] = set()
    stack = [entry_path]
    while stack:
        current = stack.pop()
        resolved = current.resolve()
        if resolved in visited:
            continue
        visited.add(resolved)
        try:
            key = resolved.relative_to(root.resolve()).as_posix()
        except ValueError:
            key = current.as_posix()
        if not current.is_file():
            times[key] = None
            continue
        text = current.read_text(encoding="utf-8")
        times[key] = file_time(current)
        for kind, token, _ in Lexer(text, str(current)):
            if kind == Lexer.FILENAME:
                include_name = str(token)
                candidate = entry_path.parent / include_name
                if not candidate.is_file():
                    candidate = current.parent / include_name
                stack.append(candidate)
    return dict(sorted(times.items()))


def _sources_identity(source_dir: Path) -> dict[str, object]:
    sources: dict[str, object] = {}
    for name in ("MapleMono.designspace", "MapleMono-Italic.designspace"):
        path = source_dir / name
        group: dict[str, object] = {name: file_time(path)}
        sources["italic" if "Italic" in name else "regular"] = group
        if not path.is_file():
            continue
        document = DesignSpaceDocument.fromfile(path)
        for source in document.sources:
            ufo_path = (
                Path(source.path)
                if source.path is not None
                else (source_dir / source.filename if source.filename else None)
            )
            if ufo_path is None:
                continue
            rel_ufo = source.filename or ufo_path.name
            group[rel_ufo] = tree_times(ufo_path)
    return sources


def _base_feature_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> dict[str, object]:
    source_dir = Path(runtime_context.src_dir)
    if font_config.apply_fea_file:
        regular = fea_tree_times(
            Path(runtime_context.feature_file_path(False, False)),
            source_dir,
        )
        italic = fea_tree_times(
            Path(runtime_context.feature_file_path(True, False)),
            source_dir,
        )
        return {"mode": "file", "regular": regular, "italic": italic}

    return {"mode": "generated"}


def base_cache_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    build_record: dict[str, Any],
) -> dict[str, Any]:
    record = {
        name: build_record[name]
        for name in (
            "family_name",
            "font_version",
            "line_height",
            "width",
            "ligature",
            "remove_tag_liga",
            "infinite_arrow",
            "standard_zero",
            "weight_mapping",
            "codepoint_alias",
        )
    }
    record["feature_freeze"] = normalize_feature_freeze(
        font_config.feature_freeze, font_config.enable_ligature
    )
    return {
        "config": record,
        "normal": font_config.feature.normal,
        "legacy_thin": font_config.legacy_thin_weight_class,
        "vertical_metric": list(font_config.vertical_metric),
        "glyph_width": font_config.glyph_width,
        "version_str": font_config.version_str,
        "beta": font_config.beta,
        "sources": _sources_identity(Path(runtime_context.src_dir)),
        "features": _base_feature_identity(font_config, runtime_context),
        "compile_logic": logic_digest(*COMPILE_LOGIC),
        "postprocess_logic": logic_digest(*POSTPROCESS_LOGIC),
        "versions": package_version_map(_COMPILER_PACKAGES),
    }
