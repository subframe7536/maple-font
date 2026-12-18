from __future__ import annotations

import importlib.metadata
import shutil
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.feaLib.lexer import Lexer

from scripts.pipeline.compile import resolve_config_compiler_route

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan

FONT_ARTIFACT_SUFFIXES = {".otf", ".ttf", ".woff", ".woff2", ".zip"}
IGNORED_OUTPUT_DIRS = {".cjk-temp", "temp"}

DEFAULT_STATIC_STYLES: tuple[str, ...] = (
    "Thin",
    "ThinItalic",
    "ExtraLight",
    "ExtraLightItalic",
    "Light",
    "LightItalic",
    "Regular",
    "Italic",
    "Medium",
    "MediumItalic",
    "SemiBold",
    "SemiBoldItalic",
    "Bold",
    "BoldItalic",
    "ExtraBold",
    "ExtraBoldItalic",
)

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
_BASE_TRANSFORM_FILES: tuple[str, ...] = (
    "feature/apply/__init__.py",
    "feature/apply/fonts.py",
    "feature/apply/source.py",
    "font_ops/designspace.py",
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


def variable_output_dir(output_root: str | Path, locale: str | None = None) -> Path:
    root = Path(output_root)
    if locale is None:
        return root / "Variable"
    return root / f"Variable-{locale}"


def static_output_dir(output_root: str | Path, locale: str) -> Path:
    return Path(output_root) / locale


def merged_variable_name(postscript_prefix: str, italic: bool) -> str:
    suffix = "-Italic" if italic else ""
    return f"{postscript_prefix}{suffix}[wght].ttf"


def expected_variable_font_paths(
    output_dir: str | Path,
    family_name_compact: str,
) -> list[Path]:
    directory = Path(output_dir)
    return [
        directory / f"{family_name_compact}[wght].ttf",
        directory / f"{family_name_compact}-Italic[wght].ttf",
    ]


def is_target_style_file(file_name: str, target_styles: list[str] | None) -> bool:
    if target_styles is None:
        return True
    stem = file_name
    for suffix in (".woff2", ".ttf", ".otf"):
        stem = stem.removesuffix(suffix)
    return stem.rsplit("-", 1)[-1] in target_styles


def expected_static_styles(target_styles: list[str] | None) -> tuple[str, ...]:
    if target_styles is not None:
        return tuple(target_styles)
    return DEFAULT_STATIC_STYLES


def expected_static_font_paths(
    output_dir: str | Path,
    family_name_compact: str,
    target_styles: list[str] | None,
    extension: str = ".ttf",
) -> list[Path]:
    """Return the exact static artifacts owned by the current build."""
    directory = Path(output_dir)
    return [
        directory
        / (
            f"{family_name_compact}-{style}.woff2"
            if extension == ".woff2"
            else f"{family_name_compact}-{style}{extension}"
        )
        for style in expected_static_styles(target_styles)
    ]


def expected_base_stage_paths(
    stage: str,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
) -> list[Path]:
    if stage == "variable":
        return expected_variable_font_paths(
            runtime_context.output_variable,
            font_config.family_name_compact,
        )

    if stage in {"ttf", "otf"}:
        output_dir = Path(
            runtime_context.output_ttf if stage == "ttf" else runtime_context.output_otf
        )
        return expected_static_font_paths(
            output_dir,
            font_config.family_name_compact,
            target_styles,
            f".{stage}",
        )

    if stage == "ttf-autohint":
        return expected_static_font_paths(
            runtime_context.output_ttf_hinted,
            font_config.family_name_compact,
            target_styles,
        )

    if stage == "woff2":
        return expected_static_font_paths(
            runtime_context.output_woff2,
            font_config.family_name_compact,
            target_styles,
            ".woff2",
        )

    raise ValueError(f"Unknown base stage: {stage}")


def expected_nf_stage_paths(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
) -> list[Path]:
    symbol = font_config.get_nf_variant().symbol
    output_dir = Path(runtime_context.output_nf)
    return [
        output_dir / f"{font_config.family_name_compact}-{symbol}-{style}.ttf"
        for style in expected_static_styles(target_styles)
    ]


def expected_nf_variable_stage_paths(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> list[Path]:
    output_dir = Path(runtime_context.output_nf_variable)
    symbol = font_config.get_nf_variant().symbol
    prefix = f"{font_config.family_name_compact}-{symbol}"
    return [
        output_dir / f"{prefix}[wght].ttf",
        output_dir / f"{prefix}-Italic[wght].ttf",
    ]


def expected_cjk_stage_paths(
    output_locale: str,
    cjk_mode: Literal["variable", "static"] | None,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
) -> list[Path]:
    nf_directory_name = font_config.get_nf_variant().directory_name
    nf_prefix = f"{nf_directory_name}-"
    is_nf_output = output_locale.startswith(nf_prefix)
    locale_name = output_locale.removeprefix(nf_prefix)
    prefix = f"{font_config.family_name_compact}-{locale_name}"
    if is_nf_output:
        prefix = (
            f"{font_config.family_name_compact}-"
            f"{font_config.get_nf_variant().symbol}-{locale_name}"
        )
    if cjk_mode == "variable":
        directory = variable_output_dir(
            runtime_context.output_dir,
            output_locale,
        )
        return [
            directory / merged_variable_name(prefix, italic) for italic in (False, True)
        ]
    directory = static_output_dir(runtime_context.output_dir, output_locale)
    return [
        directory / f"{prefix}-{style}.ttf"
        for style in expected_static_styles(target_styles)
    ]


def require_existing_files(paths: list[Path], stage: str) -> None:
    """Fail before scheduling a stage when an explicit input is unavailable."""
    missing = [path for path in paths if not path.is_file()]
    if missing:
        formatted = ", ".join(str(path) for path in missing)
        raise FileNotFoundError(f"Missing {stage} input files: {formatted}")


def require_unique_targets(paths: list[Path], stage: str) -> None:
    """Reject output collisions before parallel work can overwrite a result."""
    seen: set[Path] = set()
    duplicates: list[Path] = []
    for path in paths:
        if path in seen and path not in duplicates:
            duplicates.append(path)
        seen.add(path)
    if duplicates:
        formatted = ", ".join(str(path) for path in duplicates)
        raise ValueError(f"Duplicate {stage} output paths: {formatted}")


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
    times = [path.stat().st_mtime_ns for path in root.rglob(pattern)]
    if pattern == "*":
        times.append(root.stat().st_mtime_ns)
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
                stack.append(entry_path.parent / str(token))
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


def cleanup_unselected_base_formats(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> None:
    if not font_config.wants_format("variable"):
        shutil.rmtree(runtime_context.output_variable, ignore_errors=True)
    if not font_config.wants_format("ttf"):
        shutil.rmtree(runtime_context.output_ttf, ignore_errors=True)
    if not font_config.wants_format("ttf-autohint"):
        shutil.rmtree(runtime_context.output_ttf_hinted, ignore_errors=True)


def ensure_base_output_dirs(
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan | None = None,
) -> None:
    makedirs(runtime_context.output_dir, exist_ok=True)
    if plan is None:
        makedirs(runtime_context.output_variable, exist_ok=True)
        makedirs(runtime_context.output_ttf, exist_ok=True)
        makedirs(runtime_context.output_ttf_hinted, exist_ok=True)
        return
    if plan.expose_variable:
        makedirs(runtime_context.output_variable, exist_ok=True)
    if plan.expose_ttf:
        makedirs(runtime_context.output_ttf, exist_ok=True)
    if plan.expose_ttf_autohint:
        makedirs(runtime_context.output_ttf_hinted, exist_ok=True)
