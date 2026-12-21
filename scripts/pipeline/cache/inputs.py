from __future__ import annotations

import importlib.metadata
from fnmatch import fnmatchcase
from os import scandir
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.feaLib.lexer import Lexer

from scripts.config.normalize import normalize_feature_freeze
from scripts.pipeline.cache.manifest import file_signature
from scripts.utils.hashing import hash_json

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
_BASE_TRANSFORM_FILES: tuple[str, ...] = (
    "feature/apply/__init__.py",
    "feature/apply/fonts.py",
    "feature/apply/source.py",
    "feature/compiler.py",
    "font_ops/designspace.py",
    "font_ops/fonttools.py",
    "font_ops/transform/__init__.py",
    "font_ops/transform/cjk.py",
    "font_ops/transform/glyph.py",
    "font_ops/metadata.py",
    "font_ops/metrics.py",
    "font_ops/names.py",
    "font_ops/opentype.py",
    "pipeline/base.py",
    "pipeline/compile.py",
    "pipeline/compiler/__init__.py",
    "pipeline/compiler/googlefonts.py",
    "pipeline/compiler/workers.py",
    "config/normalize.py",
    "pipeline/sources.py",
)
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


def module_times(relative_paths: tuple[str, ...]) -> dict[str, str | None]:
    return {name: file_time(_SCRIPTS_DIR / name) for name in relative_paths}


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

    return {"generator": tree_times(_SCRIPTS_DIR / "feature", "*.py")}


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
        "transforms": module_times(_BASE_TRANSFORM_FILES),
        "versions": package_version_map(_COMPILER_PACKAGES),
    }
