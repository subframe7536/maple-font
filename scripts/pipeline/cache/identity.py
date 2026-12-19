from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.cjk.assets import static_base_dir
from scripts.cjk.cache import variable_paths
from scripts.cjk.config import serialize_cjk_build_config
from scripts.pipeline.artifacts import (
    fea_tree_times,
    file_time,
    module_times,
    package_version_map,
    tree_times,
)
from scripts.pipeline.cache.manifest import stage_identity
from scripts.pipeline.nerd_fonts import should_use_font_patcher

if TYPE_CHECKING:
    from collections.abc import Callable

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan


def compilation_identity(
    base: dict[str, Any], *, instances: bool = False
) -> dict[str, Any]:
    """Project the shared snapshot onto inputs consumed before post-processing."""
    excluded = {"version_str", "legacy_thin"}
    if instances:
        excluded.add("production_names")
    inputs = {k: v for k, v in base.items() if k not in excluded}
    inputs["config"] = {
        k: v
        for k, v in base["config"].items()
        if k not in {"version", "font_version", "codepoint_alias"}
    }
    postprocess = {
        "pipeline/base.py",
        "font_ops/metadata.py",
        "font_ops/names.py",
        "font_ops/opentype.py",
    }
    inputs["transforms"] = {
        k: v
        for k, v in base["transforms"].items()
        if k not in postprocess and not (instances and k.startswith("pipeline/compile"))
    }
    return inputs


def nf_asset_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> dict[str, object]:
    src_dir = Path(runtime_context.src_dir)
    variant = font_config.get_nf_variant()
    asset = variant.base_path(src_dir)
    base_assets = {asset.name: file_time(asset) if asset.is_file() else "missing"}
    use_patcher = should_use_font_patcher(font_config)
    patcher_script = src_dir.parent / "FontPatcher" / "font-patcher"
    return {
        "variant": variant.symbol,
        "use_font_patcher": use_patcher,
        "base_assets": base_assets,
        "font_patcher": (
            file_time(patcher_script)
            if use_patcher and patcher_script.is_file()
            else None
        ),
        "transforms": module_times(("font_ops/nerd_font.py", "pipeline/nerd_fonts.py")),
    }


def cjk_base_identity(
    font_config: ResolvedConfig,
    entry: ResolvedCJKBuildEntry,
    mode: str,
) -> dict[str, Any]:
    config = entry.build_config
    source = Path(config.source.path)
    inputs: dict[str, object] = {
        "entry": serialize_cjk_build_config(config),
        "naming": asdict(config.naming),
        "version": font_config.version_str,
        "beta": font_config.beta,
        "freeze": font_config.freeze_config_str,
        "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
        "root": str(config.output.dir.resolve()),
        "source": tree_times(source) if source.is_dir() else file_time(source),
        "feature_font": {
            str(config.feature_font_path): file_time(config.feature_font_path)
        },
        "transforms": module_times(
            (
                "cjk/builder/__init__.py",
                "cjk/builder/runner.py",
                "cjk/italic.py",
                "cjk/source.py",
                "cjk/masters.py",
                "cjk/variable.py",
                "cjk/instances.py",
                "cjk/postprocess.py",
                "cjk/outlines.py",
                "font_ops/names.py",
            )
        ),
        "versions": package_version_map(("fontTools",)),
    }
    return stage_identity(inputs, f"{entry.locale_name.lower()}-{mode}-base")


def cjk_feature_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
) -> dict[str, object]:
    source_dir = Path(runtime_context.src_dir)
    if font_config.apply_fea_file:
        return {
            "mode": "file",
            "regular": fea_tree_times(
                Path(runtime_context.feature_file_path(False, True)),
                source_dir,
            ),
            "italic": fea_tree_times(
                Path(runtime_context.feature_file_path(True, True)),
                source_dir,
            ),
        }
    return {"mode": "generated"}


def compute_stage_cache_identity(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan,
    build_record: dict[str, Any],
    stage: str,
    cjk_targets: list[tuple[str, ResolvedCJKBuildEntry, str]] | None = None,
    resolve_dependency: Callable[
        [str, list[tuple[str, ResolvedCJKBuildEntry, str]] | None], dict[str, Any]
    ]
    | None = None,
) -> dict[str, Any]:
    dep_fn = resolve_dependency or (
        lambda name, targets: compute_stage_cache_identity(
            font_config,
            runtime_context,
            plan,
            build_record,
            name,
            targets,
            resolve_dependency=resolve_dependency,
        )
    )
    dependencies = {
        name: dep_fn(name, cjk_targets)
        for name in plan.dependencies(font_config, stage, cjk_targets)
    }
    target_styles = list(plan.target_styles) if plan.target_styles is not None else None
    if stage in {"variable", "ttf", "otf"}:
        inputs: dict[str, object] = {
            "family_name": font_config.family_name,
            "production_names": plan.cjk_mode != "static",
            "target_styles": None if stage == "variable" else target_styles,
        }
    elif stage in {"raw-variable", "raw-ttf", "raw-otf"}:
        inputs = {
            "production_names": plan.cjk_mode != "static",
            "target_styles": None if stage == "raw-variable" else target_styles,
        }
    elif stage == "ttf-autohint":
        inputs = {
            "ttfautohint_param": font_config.ttfautohint_param,
            "target_styles": target_styles,
            "transforms": module_times(("font_ops/hinting.py", "pipeline/derived.py")),
            "versions": package_version_map(("ttfautohint-py",)),
        }
    elif stage == "woff2":
        inputs = {
            "target_styles": target_styles,
            "transforms": module_times(
                ("font_ops/conversion.py", "pipeline/derived.py")
            ),
            "versions": package_version_map(("fontTools", "brotli")),
        }
    elif stage == "nf":
        inputs = {
            "nerd_font": build_record.get("nerd_font"),
            "target_styles": target_styles,
            "assets": nf_asset_identity(font_config, runtime_context),
        }
    elif stage == "nf-variable":
        inputs = {
            "nerd_font": build_record.get("nerd_font"),
            "assets": nf_asset_identity(font_config, runtime_context),
        }
    elif plan.cjk_mode and (
        cjk_targets is None
        or stage in {target_stage for target_stage, _entry, _locale in cjk_targets}
    ):
        cjk_target = (
            next(
                (
                    (entry, output_locale)
                    for target_stage, entry, output_locale in cjk_targets
                    if target_stage == stage
                ),
                None,
            )
            if cjk_targets
            else None
        )
        if cjk_target is not None:
            entry, output_locale = cjk_target
            config = entry.build_config
            assets = (
                variable_paths(config)
                if plan.cjk_mode == "variable"
                else tuple(sorted(static_base_dir(config).glob("*.ttf")))
            )
            include_nf = output_locale.startswith(
                f"{font_config.get_nf_variant().directory_name}-"
            )
            base = cjk_base_identity(font_config, entry, plan.cjk_mode)
            dependencies[base["stage"]] = base
            inputs = {
                "common_options": entry.common_options.to_dict(),
                "output_locale": output_locale,
                "cjk_format": plan.cjk_mode,
                "target_styles": (target_styles if plan.cjk_mode == "static" else None),
                "ttfautohint_param": font_config.ttfautohint_param
                if plan.cjk_mode == "static" and entry.common_options.use_hinted
                else None,
                "bases": {
                    path.name: file_time(path) if path.is_file() else "missing"
                    for path in assets
                },
                "nf_assets": nf_asset_identity(font_config, runtime_context)
                if include_nf
                else None,
                "nf_config": build_record.get("nerd_font") if include_nf else None,
                "features": cjk_feature_identity(font_config, runtime_context),
                "transforms": module_times(
                    (
                        "cjk/static.py",
                        "cjk/variable.py",
                        "pipeline/cjk/static.py",
                        "pipeline/cjk/variable.py",
                        "font_ops/merge.py",
                        "cjk/postprocess.py",
                        "cjk/instances.py",
                    )
                ),
            }
        else:
            inputs = {"record": build_record}
    else:
        inputs = {"record": build_record}
    return stage_identity(inputs, stage, dependencies)
