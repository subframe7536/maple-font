from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.cjk.assets import static_base_dir
from scripts.cjk.cache import published_digest, variable_paths
from scripts.cjk.config import serialize_cjk_build_config
from scripts.pipeline.cache.inputs import (
    fea_tree_times,
    file_time,
    module_times,
    package_version_map,
    tree_times,
)
from scripts.pipeline.cache.manifest import stage_identity
from scripts.pipeline.nerd_fonts import should_use_font_patcher
from scripts.utils.downloads import cached_download_path

if TYPE_CHECKING:
    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.plan import BuildPlan, CJKTarget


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
    use_patcher = should_use_font_patcher(font_config)
    asset = variant.base_path(src_dir)
    base_assets = (
        {}
        if use_patcher
        else {asset.name: file_time(asset) if asset.is_file() else "missing"}
    )
    patcher_dir = src_dir.parent / "FontPatcher"
    patcher_script = patcher_dir / "font-patcher"
    glyphnames_json = patcher_dir / "glyphnames.json"
    return {
        "variant": variant.symbol,
        "use_font_patcher": use_patcher,
        "font_forge_bin": runtime_context.font_forge_bin if use_patcher else None,
        "base_assets": base_assets,
        "font_patcher": (
            file_time(patcher_script)
            if use_patcher and patcher_script.is_file()
            else None
        ),
        "glyphnames_json": (
            file_time(glyphnames_json)
            if use_patcher and glyphnames_json.is_file()
            else None
        ),
        "transforms": module_times(
            (
                "font_ops/nerd_font.py",
                "font_ops/merge.py",
                "font_ops/subset.py",
                "cjk/variable.py",
                "pipeline/nerd_fonts.py",
            )
        ),
    }


def cjk_base_identity(
    font_config: ResolvedConfig,
    entry: ResolvedCJKBuildEntry,
    mode: str,
    *,
    official: bool = False,
    official_variable: bool = False,
    source_digest: str | None = None,
) -> dict[str, Any]:
    config = entry.build_config
    digest = published_digest(config, mode) if entry.download_locale else None
    if official and digest:
        return stage_identity(
            {
                "origin": "official",
                "published": digest,
                "root": str(config.output.dir.resolve()),
            },
            f"{entry.locale_name.lower()}-{mode}-base",
        )
    inputs: dict[str, object] = {
        "published": digest,
        "variable_digest": published_digest(config, "variable")
        if mode == "static" and entry.download_locale
        else None,
        "variable_inputs": [file_time(p) for p in variable_paths(config)]
        if mode == "static"
        else None,
        "entry": serialize_cjk_build_config(config),
        "naming": asdict(config.naming),
        "version": font_config.version_str,
        "beta": font_config.beta,
        "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
        "root": str(config.output.dir.resolve()),
        "feature_font": {
            str(config.feature_font_path): file_time(config.feature_font_path)
        },
        "transforms": module_times(
            (
                "cjk/builder/__init__.py",
                *(("cjk/builder/static.py",) if mode == "static" else ()),
                "cjk/variable.py",
                "cjk/instances.py",
                "cjk/postprocess.py",
                "cjk/outlines.py",
                "font_ops/names.py",
            )
        ),
        "versions": package_version_map(("fontTools",)),
    }
    if mode == "static" and official_variable:
        inputs["origin"] = "published-variable"
        inputs["entry"] = {"locale_name": config.locale_name}
    else:
        source = Path(config.source.path)
        download = config.source.download
        if download is not None:
            if source_digest is None:
                cached = cached_download_path(
                    source, download.url, download.path_in_archive, download.sha256
                )
                signature = file_time(cached) if cached is not None else None
                if cached is not None and signature is not None:
                    digest = signature.rsplit(":", 1)[-1]
                    if digest == cached.parent.name:
                        source_digest = digest
            inputs["source"] = source_digest
        else:
            inputs["source"] = (
                tree_times(source) if source.is_dir() else file_time(source)
            )
        inputs["source_transforms"] = module_times(
            (
                "cjk/builder/runner.py",
                "cjk/italic.py",
                "cjk/source.py",
                "cjk/masters.py",
                "font_ops/subset.py",
                "font_ops/merge.py",
                "font_ops/transform/glyph.py",
                "font_ops/metadata.py",
                "font_ops/fonttools.py",
            )
        )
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
    dependencies: dict[str, Any],
    *,
    official_base: bool = False,
    official_variable: bool = False,
    resolved_base: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target_styles = plan.target_styles
    if stage in {"variable", "ttf", "otf"}:
        inputs: dict[str, object] = {
            "family_name": font_config.family_name,
            "production_names": True,
            "target_styles": None if stage == "variable" else target_styles,
        }
    elif stage in {"raw-variable", "raw-ttf", "raw-otf"}:
        inputs = {
            "production_names": True,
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
    elif plan.cjk_mode and stage in plan.cjk_targets:
        target = plan.cjk_targets[stage]
        base = resolved_base or cjk_base_identity(
            font_config,
            target.entry,
            plan.cjk_mode,
            official=official_base,
            official_variable=official_variable,
        )
        dependencies = {**dependencies, base["stage"]: base}
        inputs = _cjk_inputs(font_config, runtime_context, plan, build_record, target)
    else:
        inputs = {"record": build_record}
    return stage_identity(inputs, stage, dependencies)


def _cjk_inputs(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    plan: BuildPlan,
    build_record: dict[str, Any],
    target: CJKTarget,
) -> dict[str, object]:
    config = target.entry.build_config
    options = target.entry.common_options
    static = plan.cjk_mode == "static"
    if static and plan.target_styles:
        assets = [
            static_base_dir(config) / f"{config.naming.static_file_prefix}-{style}.ttf"
            for style in plan.target_styles
        ]
    elif static:
        assets = sorted(static_base_dir(config).glob("*.ttf"))
    else:
        assets = variable_paths(config)
    options_dict = {k: v for k, v in options.to_dict().items() if k != "clean_cache"}
    return {
        "entry": serialize_cjk_build_config(config),
        "naming": asdict(config.naming),
        "metrics": [config.hhea_metrics, config.os2_metrics, config.post_metrics],
        "common_options": options_dict,
        "output_locale": target.output_locale,
        "cjk_format": plan.cjk_mode,
        "target_styles": plan.target_styles if static else None,
        "ttfautohint_param": font_config.ttfautohint_param
        if static and options.use_hinted
        else None,
        "ttfautohint_versions": package_version_map(("ttfautohint-py",))
        if static and options.use_hinted
        else None,
        "bases": {
            path.name: file_time(path) if path.is_file() else "missing"
            for path in assets
        },
        "nf_assets": nf_asset_identity(font_config, runtime_context)
        if target.include_nf
        else None,
        "nf_config": build_record.get("nerd_font") if target.include_nf else None,
        "legacy_italic_mapping": file_time(config.feature_font_path)
        if not static and target.entry.download_locale
        else None,
        "features": cjk_feature_identity(font_config, runtime_context),
        "transforms": module_times(
            (
                "cjk/static.py",
                "cjk/variable.py",
                "pipeline/cjk/static.py",
                "pipeline/cjk/variable.py",
                "font_ops/merge.py",
                "font_ops/hinting.py",
                "cjk/postprocess.py",
                "cjk/instances.py",
            )
        ),
    }
