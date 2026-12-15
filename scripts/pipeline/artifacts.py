from __future__ import annotations

import importlib.metadata
import re
import shutil
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fontTools.designspaceLib import DesignSpaceDocument

from scripts.feature.compiler import generate_fea_string
from scripts.utils.hashing import hash_bytes, hash_file, hash_files, hash_json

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

_FEA_INCLUDE_PATTERN = re.compile(r"^\s*include\(([^)]+)\)\s*;", re.MULTILINE)
_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
_BASE_TRANSFORM_FILES: tuple[str, ...] = (
    "feature/apply.py",
    "font_ops/designspace.py",
    "font_ops/glyphs.py",
    "font_ops/glyph_transform.py",
    "font_ops/metadata.py",
    "font_ops/metrics.py",
    "font_ops/names.py",
    "font_ops/opentype.py",
    "pipeline/base.py",
    "pipeline/compile.py",
    "pipeline/sources.py",
)
_COMPILER_PACKAGES: tuple[str, ...] = (
    "fontmake",
    "fontTools",
    "gftools",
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


def module_files_digest(relative_paths: tuple[str, ...]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for rel_path in sorted(relative_paths):
        candidate = _SCRIPTS_DIR / rel_path
        hashes[rel_path] = hash_file(candidate) if candidate.is_file() else "missing"
    return hashes


def collect_fea_tree_hashes(entry_path: Path, root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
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
            hashes[key] = "missing"
            continue
        text = current.read_text(encoding="utf-8")
        hashes[key] = hash_bytes(text.encode("utf-8"))
        for match in _FEA_INCLUDE_PATTERN.finditer(text):
            included = match.group(1).strip().strip("\"'")
            if included:
                stack.append(current.parent / included)
    return dict(sorted(hashes.items()))


def _sources_identity(source_dir: Path) -> dict[str, object]:
    dimensions_map: dict[str, object] = {}
    designspace_hashes: dict[str, str] = {}
    ufo_hashes: dict[str, str] = {}
    resolved_root = source_dir.resolve()

    for path in sorted(source_dir.glob("*.designspace")):
        document = DesignSpaceDocument.fromfile(path)
        dimensions = document.lib.get("GSDimensionPlugin.Dimensions")
        if not isinstance(dimensions, dict) or not dimensions:
            raise ValueError(
                "Designspace is missing GSDimensionPlugin.Dimensions: "
                f"{path}. Run `uv run task.py designspace`."
            )
        dimensions_map[path.name] = dimensions
        designspace_hashes[path.name] = hash_file(path)
        for source in document.sources:
            ufo_path = (
                Path(source.path)
                if source.path is not None
                else (source_dir / source.filename if source.filename else None)
            )
            if ufo_path is None:
                continue
            rel_ufo = source.filename or ufo_path.name
            if not ufo_path.is_dir():
                ufo_hashes[f"{rel_ufo}:missing"] = "missing"
                continue
            for file_path in sorted(ufo_path.rglob("*")):
                if not file_path.is_file():
                    continue
                try:
                    rel_key = file_path.resolve().relative_to(resolved_root).as_posix()
                except ValueError:
                    rel_key = f"{rel_ufo}/{file_path.relative_to(ufo_path).as_posix()}"
                ufo_hashes[rel_key] = hash_file(file_path)

    if set(dimensions_map) != {
        "MapleMono.designspace",
        "MapleMono-Italic.designspace",
    }:
        raise ValueError(
            "Expected regular and italic Maple Mono designspaces with "
            "GSDimensionPlugin.Dimensions"
        )
    return {
        "dimensions": dimensions_map,
        "designspace": designspace_hashes,
        "ufo": hash_json(ufo_hashes),
    }


def _base_feature_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> dict[str, object]:
    source_dir = Path(runtime_context.src_dir)
    if font_config.apply_fea_file:
        regular = collect_fea_tree_hashes(
            Path(runtime_context.feature_file_path(False, False)),
            source_dir,
        )
        italic = collect_fea_tree_hashes(
            Path(runtime_context.feature_file_path(True, False)),
            source_dir,
        )
        return {"mode": "file", "regular": regular, "italic": italic}

    remove_italic_calt = font_config.feature_freeze["cv35"].upper().startswith(
        "ENABLE"
    ) and not font_config.feature_freeze["cv46"].upper().startswith("ENABLE")
    return {
        "mode": "generated",
        "regular": hash_bytes(
            generate_fea_string(
                is_italic=False,
                is_cn=False,
                is_normal=font_config.feature.normal,
                is_calt=True,
                enable_infinite=font_config.infinite_arrow,
                enable_tag=not font_config.remove_tag_liga,
                remove_italic_calt=remove_italic_calt,
            ).encode("utf-8")
        ),
        "italic": hash_bytes(
            generate_fea_string(
                is_italic=True,
                is_cn=False,
                is_normal=font_config.feature.normal,
                is_calt=True,
                enable_infinite=font_config.infinite_arrow,
                enable_tag=not font_config.remove_tag_liga,
                remove_italic_calt=remove_italic_calt,
            ).encode("utf-8")
        ),
    }


def _feature_fingerprint(source_dir: Path) -> str:
    root = Path(source_dir)
    files = {
        path.relative_to(root).as_posix(): path
        for path in (root / "features").glob("*.fea")
    }
    return hash_files(files)


def base_cache_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> dict[str, Any]:
    record = font_config.to_dict()
    record.pop("nerd_font", None)
    record.pop("cjk", None)
    behavior = record.get("behavior")
    if isinstance(behavior, dict):
        for key in (
            "formats",
            "archive",
            "cache",
            "qa",
            "cjk_output_format",
            "use_cjk_both",
        ):
            behavior.pop(key, None)
    feature = record.get("feature")
    if isinstance(feature, dict):
        # Hinting is applied after the base Variable/TTF/OTF stages. It belongs
        # to the downstream ttf-autohint and NF identities, not the base font.
        feature.pop("hinted", None)
    metrics = record.get("metrics")
    if isinstance(metrics, dict):
        for key in ("pool_size", "github_mirror", "ttfautohint_param"):
            metrics.pop(key, None)
    return {
        "schema": 4,
        "config": record,
        "sources": _sources_identity(Path(runtime_context.src_dir)),
        "features": _base_feature_identity(font_config, runtime_context),
        "transforms": module_files_digest(_BASE_TRANSFORM_FILES),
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
