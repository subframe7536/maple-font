from __future__ import annotations

import shutil
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING, Literal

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


def expected_stage_paths(
    stage: str,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan,
) -> list[Path]:
    """Return this invocation's complete owned artifact set for a stage."""
    if stage == "nf":
        return expected_nf_stage_paths(font_config, runtime_context, plan.target_styles)
    if stage == "nf-variable":
        return expected_nf_variable_stage_paths(font_config, runtime_context)
    if target := plan.cjk_targets.get(stage):
        return expected_cjk_stage_paths(
            target.output_locale,
            plan.cjk_mode,
            font_config,
            runtime_context,
            plan.target_styles,
        )
    return expected_base_stage_paths(
        stage, font_config, runtime_context, plan.target_styles
    )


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


def prune_stale_outputs(
    output_dir: Path, kept_paths: list[Path], *, pattern: str = "*"
) -> None:
    """Remove stale files from a rebuilt stage directory that are not in kept_paths."""
    if not output_dir.is_dir():
        return
    kept = {path.resolve() for path in kept_paths}
    for candidate in output_dir.glob(pattern):
        if candidate.is_file() and candidate.resolve() not in kept:
            candidate.unlink()
