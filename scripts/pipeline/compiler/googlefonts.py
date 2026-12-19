from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from fontTools.designspaceLib import DesignSpaceDocument

from scripts.pipeline.compiler.branches import gftools_env, select_same_drive_workspace
from scripts.pipeline.compiler.ninja import (
    FontmakeOutput,
    _annotate_ninja_descriptions,
    _order_fvar_after_stat_stamps,
    _rewrite_stat_postprocess_rules,
    _select_ninja_targets,
    _strip_implicit_ufo_filters_from_graph,
    _use_windows_module_launcher,
)
from scripts.utils.logging import logger, set_log_task

if TYPE_CHECKING:
    from collections.abc import Mapping

    from scripts.font_ops.designspace import SourceStyle

_CANONICAL_SOURCE_NAMES: dict[SourceStyle, str] = {
    "regular": "MapleMono.designspace",
    "italic": "MapleMono-Italic.designspace",
}
_CANONICAL_VF_NAMES: dict[SourceStyle, str] = {
    "regular": "MapleMono[wght].ttf",
    "italic": "MapleMono-Italic[wght].ttf",
}


@dataclass(frozen=True, slots=True)
class GoogleFontsProviderRequest:
    sources: tuple[tuple[SourceStyle, Path], ...]
    build_formats: tuple[FontmakeOutput, ...]
    raw_variable_dir: Path
    raw_ttf_dir: Path
    raw_otf_dir: Path
    target_styles: tuple[str, ...] | None = None
    width_transform: tuple[int, int] | None = None
    production_names: bool = True
    worker_budget: int = 1


def _provider_extra_fontmake_args(
    *,
    production_names: bool,
    width_transform: tuple[int, int] | None,
) -> str:
    args = [
        "--feature-writer None",
        "--no-generate-GDEF",
        "--no-subset",
    ]
    args.append("--production-names" if production_names else "--no-production-names")
    if width_transform is not None:
        width, reference = width_transform
        args.append(
            f'--filter "scripts.font_ops.transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


def _stage_designspace_for_provider(
    source_path: Path,
    dest_path: Path,
) -> DesignSpaceDocument:
    """Write an isolated designspace referencing existing UFOs without copying them."""
    resolved_src = source_path.resolve()
    document = DesignSpaceDocument.fromfile(resolved_src)
    dest_dir = dest_path.parent.resolve()
    for source in document.sources:
        ufo_path = (
            Path(source.path).resolve()
            if source.path is not None
            else (resolved_src.parent / source.filename).resolve()
            if source.filename
            else None
        )
        if ufo_path is None:
            continue
        source.filename = os.path.relpath(ufo_path, dest_dir)
        source.path = str(ufo_path)
    document.write(dest_path)
    return document


def _sync_stat_weight_values(
    stat_config: Any,
    documents: Mapping[SourceStyle, DesignSpaceDocument],
) -> Any:
    """Filter STAT entries to active VFs and sync custom weight-mapping coordinates."""
    if not isinstance(stat_config, dict):
        return stat_config

    updated: dict[str, Any] = {}
    for style, document in documents.items():
        vf_name = _CANONICAL_VF_NAMES[style]
        if vf_name not in stat_config:
            continue
        weight_axis = document.getAxis("Weight")
        weight_by_name: dict[str, float] = {}
        for instance in document.instances:
            style_name = (instance.styleName or "").strip()
            base_weight_name = style_name.removesuffix("Italic").strip() or "Regular"
            if instance.location and "Weight" in instance.location:
                raw_weight = instance.location["Weight"]
                if isinstance(raw_weight, (int, float)):
                    user_weight = (
                        weight_axis.map_backward(float(raw_weight))
                        if weight_axis is not None
                        else float(raw_weight)
                    )
                    weight_by_name[base_weight_name] = float(user_weight)
        bold_weight = weight_by_name.get("Bold")
        axes_out: list[dict[str, Any]] = []
        for axis in stat_config[vf_name]:
            axis_copy = dict(axis)
            if axis_copy.get("tag") == "wght" and isinstance(
                axis_copy.get("values"), list
            ):
                new_values: list[dict[str, Any]] = []
                for entry in axis_copy["values"]:
                    entry_copy = dict(entry)
                    name = entry_copy.get("name")
                    if isinstance(name, str) and name in weight_by_name:
                        entry_copy["value"] = round(weight_by_name[name])
                    if "linkedValue" in entry_copy and bold_weight is not None:
                        entry_copy["linkedValue"] = round(bold_weight)
                    new_values.append(entry_copy)
                axis_copy["values"] = new_values
            axes_out.append(axis_copy)
        updated[vf_name] = axes_out
    return updated


def _derive_family_name_from_designspaces(
    documents: Mapping[SourceStyle, DesignSpaceDocument],
) -> str:
    for document in documents.values():
        for source in document.sources:
            if source.familyName:
                return source.familyName
        for instance in document.instances:
            if instance.familyName:
                return instance.familyName
    return "Maple Mono"


def _extract_designspace_weight_entries(
    document: DesignSpaceDocument,
) -> tuple[list[tuple[str, str, int]], int]:
    weight_axis = document.getAxis("Weight")
    default_weight = (
        round(float(weight_axis.default))
        if weight_axis is not None and weight_axis.default is not None
        else 400
    )
    seen: dict[str, tuple[str, int]] = {}
    for instance in document.instances:
        if not instance.lib.get("com.schriftgestaltung.export", True):
            continue
        style_name = (instance.styleName or "").strip()
        if not style_name:
            continue
        base_weight_name = style_name.removesuffix("Italic").strip() or "Regular"
        if instance.location and "Weight" in instance.location:
            raw_weight = instance.location["Weight"]
            if isinstance(raw_weight, (int, float)):
                user_weight = (
                    weight_axis.map_backward(float(raw_weight))
                    if weight_axis is not None
                    else float(raw_weight)
                )
                seen[base_weight_name] = (style_name, round(float(user_weight)))
    entries = sorted(
        [
            (base_name, style_name, weight)
            for base_name, (style_name, weight) in seen.items()
        ],
        key=lambda item: item[2],
    )
    return entries, default_weight


def _build_stat_config_from_designspaces(
    documents: Mapping[SourceStyle, DesignSpaceDocument],
) -> dict[str, list[dict[str, Any]]]:
    """Derive official gftools STAT config directly from effective staged sources."""
    stat_config: dict[str, list[dict[str, Any]]] = {}
    for style, document in documents.items():
        vf_name = _CANONICAL_VF_NAMES[style]
        entries, default_weight = _extract_designspace_weight_entries(document)
        bold_weight = next(
            (
                weight
                for base_name, _style_name, weight in entries
                if base_name == "Bold"
            ),
            None,
        )
        wght_values: list[dict[str, Any]] = []
        for base_name, _style_name, weight in entries:
            entry: dict[str, Any] = {"name": base_name, "value": weight}
            if weight == default_weight:
                if bold_weight is not None and bold_weight != default_weight:
                    entry["linkedValue"] = bold_weight
                entry["flags"] = 2
            wght_values.append(entry)
        ital_values: list[dict[str, Any]] = (
            [{"name": "Italic", "value": 1}]
            if style == "italic"
            else [{"name": "Roman", "value": 0, "linkedValue": 1, "flags": 2}]
        )
        stat_config[vf_name] = [
            {"name": "Weight", "tag": "wght", "values": wght_values},
            {"name": "Italic", "tag": "ital", "values": ital_values},
        ]
    return stat_config


def _build_fvar_instances_from_designspaces(
    documents: Mapping[SourceStyle, DesignSpaceDocument],
) -> dict[str, list[dict[str, Any]]]:
    """Derive official gftools fvarInstances config so custom weight mappings survive fix."""
    fvar_config: dict[str, list[dict[str, Any]]] = {}
    for style, document in documents.items():
        vf_name = _CANONICAL_VF_NAMES[style]
        entries, _default_weight = _extract_designspace_weight_entries(document)
        fvar_config[vf_name] = [
            {"name": style_name, "coordinates": {"wght": weight}}
            for _base_name, style_name, weight in entries
        ]
    return fvar_config


def _stream_command(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    label: str,
) -> None:
    """Run a subprocess streaming progress lines and retaining full failure context."""
    logger.debug("Run %s: %s", label, " ".join(command))
    output_lines: list[str] = []
    with subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    ) as process:
        assert process.stdout is not None
        for raw_line in process.stdout:
            line = raw_line.rstrip()
            if not line:
                continue
            output_lines.append(line)
            if re.match(r"^\[\d+/\d+\]\s+", line):
                logger.info("%s", line)
            else:
                logger.debug("%s: %s", label, line)
        return_code = process.wait()
    if return_code != 0:
        tail = "\n".join(output_lines[-40:])
        raise RuntimeError(f"{label} failed with exit code {return_code}:\n{tail}")


def compile_googlefonts_provider(request: GoogleFontsProviderRequest) -> None:
    """Compile requested formats through the pinned official Google Fonts provider."""
    if not request.build_formats or not request.sources:
        return
    set_log_task("gftools")
    workspace = select_same_drive_workspace(
        request.raw_variable_dir.parent,
        [path for _style, path in request.sources],
    )
    with tempfile.TemporaryDirectory(dir=workspace, prefix="gf-provider-") as tmp:
        root = Path(tmp)
        staged_docs: dict[SourceStyle, DesignSpaceDocument] = {}
        staged_source_names: list[str] = []
        for style, source_path in request.sources:
            canonical_name = _CANONICAL_SOURCE_NAMES[style]
            staged_docs[style] = _stage_designspace_for_provider(
                source_path, root / canonical_name
            )
            staged_source_names.append(canonical_name)

        config: dict[str, Any] = {
            "sources": staged_source_names,
            "axisOrder": ["wght", "ital"],
            "familyName": _derive_family_name_from_designspaces(staged_docs),
            "reverseOutlineDirection": True,
            "outputDir": "out",
            "vfDir": "$outputDir/variable",
            "ttDir": "$outputDir/ttf",
            "otDir": "$outputDir/otf",
            "woffDir": "$outputDir/webfonts",
            "buildVariable": "variable" in request.build_formats,
            "buildStatic": (
                "ttf" in request.build_formats or "otf" in request.build_formats
            ),
            "buildTTF": "ttf" in request.build_formats,
            "buildOTF": "otf" in request.build_formats,
            "buildWebfont": False,
            "autohintTTF": False,
            "autohintOTF": False,
            "buildSmallCap": False,
            "flattenComponents": True,
            "decomposeTransformedComponents": True,
            "extraFontmakeArgs": _provider_extra_fontmake_args(
                production_names=request.production_names,
                width_transform=request.width_transform,
            ),
            "extraStaticFontmakeArgs": "--overlaps-backend pathops --optimize-cff 2",
        }
        if "variable" in request.build_formats:
            config["stat"] = _build_stat_config_from_designspaces(staged_docs)
            config["fvarInstances"] = _build_fvar_instances_from_designspaces(
                staged_docs
            )

        (root / "config.yaml").write_text(
            yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
        )
        env = gftools_env(root)

        logger.info(
            "Generate gftools Ninja graph (%s, workers=%s)",
            ", ".join(request.build_formats),
            max(1, request.worker_budget),
        )
        _stream_command(
            [sys.executable, "-m", "gftools.builder", "--no-ninja", "config.yaml"],
            cwd=root,
            env=env,
            label="gftools.builder",
        )

        ninja_graph = root / "build.ninja"
        _order_fvar_after_stat_stamps(ninja_graph)
        _strip_implicit_ufo_filters_from_graph(ninja_graph)
        _rewrite_stat_postprocess_rules(ninja_graph, sys.executable)
        if os.name == "nt":
            _use_windows_module_launcher(ninja_graph, sys.executable)
        rule_counts = _annotate_ninja_descriptions(ninja_graph)
        ninja_targets = _select_ninja_targets(
            ninja_graph.read_text(encoding="utf-8"),
            build_formats=request.build_formats,
            target_styles=request.target_styles,
        )
        logger.debug(
            "gftools graph edges=%s, rules=%s, selected_targets=%s",
            sum(rule_counts.values()),
            rule_counts,
            len(ninja_targets) or "all",
        )

        logger.info(
            "Run gftools Ninja build (%s target(s), workers=%s)",
            len(ninja_targets) or "all",
            max(1, request.worker_budget),
        )
        _stream_command(
            [
                sys.executable,
                "-m",
                "ninja",
                f"-j{max(1, request.worker_budget)}",
                *ninja_targets,
            ],
            cwd=root,
            env=env,
            label="ninja",
        )

        out_root = root / "out"
        if "variable" in request.build_formats:
            request.raw_variable_dir.mkdir(parents=True, exist_ok=True)
            for style, _source_path in request.sources:
                vf_src = out_root / "variable" / _CANONICAL_VF_NAMES[style]
                if not vf_src.is_file():
                    raise FileNotFoundError(
                        f"Expected variable output missing: {vf_src}"
                    )
                shutil.copyfile(vf_src, request.raw_variable_dir / f"{style}.ttf")

        for fmt, src_sub, dst_dir in (
            ("ttf", "ttf", request.raw_ttf_dir),
            ("otf", "otf", request.raw_otf_dir),
        ):
            if fmt not in request.build_formats:
                continue
            dst_dir.mkdir(parents=True, exist_ok=True)
            built_files = sorted((out_root / src_sub).glob(f"*.{fmt}"))
            if not built_files:
                raise FileNotFoundError(
                    f"No static {fmt.upper()} outputs produced in {out_root / src_sub}"
                )
            for font_path in built_files:
                shutil.copyfile(font_path, dst_dir / font_path.name)
