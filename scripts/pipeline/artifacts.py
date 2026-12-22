from __future__ import annotations

import shutil
from os import makedirs
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.pipeline.stage_specs import STAGE_SPECS

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan, CJKTarget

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
        directory / f"{family_name_compact}-{style}{extension}"
        for style in expected_static_styles(target_styles)
    ]


def _nf_prefix(font_config: ResolvedConfig) -> str:
    return f"{font_config.family_name_compact}-{font_config.get_nf_variant().symbol}"


def expected_stage_paths(
    stage: str,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan,
) -> list[Path]:
    """Return this invocation's complete owned artifact set for a stage."""
    if target := plan.cjk_targets.get(stage):
        return expected_cjk_stage_paths(
            target,
            plan.cjk_mode,
            font_config,
            runtime_context,
            plan.target_styles,
        )
    return expected_font_stage_paths(
        stage, font_config, runtime_context, plan.target_styles
    )


def expected_font_stage_paths(
    stage: str,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
) -> list[Path]:
    """Return artifacts of a base, derived or Nerd Font stage."""
    spec = STAGE_SPECS.get(stage)
    if spec is None:
        raise ValueError(f"Unknown font stage: {stage}")
    directory = Path(getattr(runtime_context, spec.output_attr))
    prefix = (
        _nf_prefix(font_config)
        if stage in {"nf", "nf-variable"}
        else font_config.family_name_compact
    )
    if stage in {"variable", "nf-variable"}:
        return expected_variable_font_paths(directory, prefix)
    return expected_static_font_paths(directory, prefix, target_styles, spec.extension)


def expected_cjk_stage_paths(
    target: CJKTarget,
    cjk_mode: Literal["variable", "static"] | None,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
) -> list[Path]:
    locale_name = target.entry.locale_name
    prefix = (
        f"{_nf_prefix(font_config)}-{locale_name}"
        if target.include_nf
        else f"{font_config.family_name_compact}-{locale_name}"
    )
    if cjk_mode == "variable":
        directory = variable_output_dir(
            runtime_context.output_dir, target.output_locale
        )
        return [
            directory / merged_variable_name(prefix, italic) for italic in (False, True)
        ]
    directory = static_output_dir(runtime_context.output_dir, target.output_locale)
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


def cleanup_unselected_base_formats(
    plan: BuildPlan,
    runtime_context: BuildRuntimeContext,
) -> None:
    if not plan.expose_variable:
        shutil.rmtree(runtime_context.output_variable, ignore_errors=True)
    if not plan.expose_ttf:
        shutil.rmtree(runtime_context.output_ttf, ignore_errors=True)
    if not plan.expose_ttf_autohint:
        shutil.rmtree(runtime_context.output_ttf_hinted, ignore_errors=True)


def ensure_base_output_dirs(
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan,
) -> None:
    makedirs(runtime_context.output_dir, exist_ok=True)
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
