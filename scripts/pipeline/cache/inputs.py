from __future__ import annotations

import importlib.metadata
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.feaLib.lexer import Lexer

from scripts.pipeline.compile import resolve_config_compiler_route

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
_BASE_TRANSFORM_FILES: tuple[str, ...] = (
    "feature/apply/__init__.py",
    "feature/apply/fonts.py",
    "feature/apply/source.py",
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
    "pipeline/compiler/branches.py",
    "pipeline/compiler/googlefonts.py",
    "pipeline/compiler/ninja/__init__.py",
    "pipeline/compiler/ninja/parse.py",
    "pipeline/compiler/ninja/rewrite.py",
    "pipeline/compiler/stat_stamp.py",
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


def file_time(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except FileNotFoundError:
        return None


def tree_times(root: Path, pattern: str = "*") -> dict[str, int] | None:
    """Track directory edits and edits to older children without reading their data."""
    if not root.is_dir():
        return None
    if pattern == "*":
        # UFO trees contain thousands of glyphs. Reuse DirEntry metadata and
        # avoid constructing a Path for every glyph in the common case.
        times = [root.stat().st_mtime_ns]
        directories = [os.fspath(root)]
        while directories:
            with os.scandir(directories.pop()) as entries:
                for entry in entries:
                    times.append(entry.stat().st_mtime_ns)
                    if entry.is_dir(follow_symlinks=False):
                        directories.append(entry.path)
    else:
        times = [
            path.stat().st_mtime_ns for path in root.rglob(pattern) if path.is_file()
        ]
    return {
        "count": len(times),
        "latest_ns": max(times, default=0),
        "total_ns": sum(times),
    }


def module_times(relative_paths: tuple[str, ...]) -> dict[str, int | None]:
    return {name: file_time(_SCRIPTS_DIR / name) for name in relative_paths}


def fea_tree_times(entry_path: Path, root: Path) -> dict[str, int | None]:
    times: dict[str, int | None] = {}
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
        sources[name] = file_time(path)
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
            sources[rel_ufo] = tree_times(ufo_path)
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
        k: v
        for k, v in build_record.items()
        if k
        not in {
            "formats",
            "use_hinted",
            "nerd_font",
            "cjk",
            "cjk_format",
            "family_name",
        }
    }
    return {
        "config": record,
        "compiler_route": resolve_config_compiler_route(font_config),
        "production_names": not (
            bool(font_config.get_selected_cjk_entries())
            and font_config.cjk_output_format == "static"
        ),
        "normal": font_config.feature.normal,
        "legacy_thin": font_config.legacy_thin_weight_class,
        "vertical_metric": list(font_config.vertical_metric),
        "glyph_width": font_config.glyph_width,
        "version_str": font_config.version_str,
        "sources": _sources_identity(Path(runtime_context.src_dir)),
        "features": _base_feature_identity(font_config, runtime_context),
        "transforms": module_times(_BASE_TRANSFORM_FILES),
        "versions": package_version_map(_COMPILER_PACKAGES),
    }
