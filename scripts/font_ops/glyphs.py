from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import yaml
from fontTools.designspaceLib import DesignSpaceDocument

from scripts.font_ops.designspace import (
    PreparedDesignspaceSource,
    SourceStyle,
    _apply_designspace_weight_mapping,
    _apply_metrics_and_width_to_sources,
    _extract_weight_axis_mapping,
    _resolve_default_source_vertical_metric,
    materialize_prepared_source,
    prepare_designspace_source,
)
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import (
    create_process_executor,
    create_thread_executor,
    run_jobs,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from concurrent.futures import Executor


FontmakeOutput = Literal["variable", "ttf", "otf"]

_CANONICAL_SOURCE_NAMES: dict[SourceStyle, str] = {
    "regular": "MapleMono.designspace",
    "italic": "MapleMono-Italic.designspace",
}
_CANONICAL_VF_NAMES: dict[SourceStyle, str] = {
    "regular": "MapleMono[wght].ttf",
    "italic": "MapleMono-Italic[wght].ttf",
}
_WINDOWS_MODULE_LAUNCHERS: tuple[tuple[str, str], ...] = (
    ("fontmake", "fontmake"),
    ("gftools-fix-font", "gftools.scripts.fix_font"),
    ("gftools-gen-stat", "gftools.scripts.gen_stat"),
    ("gftools-autohint", "gftools.scripts.autohint"),
    ("fonttools", "fontTools"),
)


@dataclass(frozen=True, slots=True)
class FontmakeBranchJob:
    designspace_path: Path
    output: FontmakeOutput
    target: Path
    interpolate: bool | str = False
    source_label: str = ""
    width_transform: tuple[int, int] | None = None
    production_names: bool = False


@dataclass(frozen=True, slots=True)
class GoogleFontsProviderRequest:
    config_yaml_path: Path
    sources: tuple[tuple[SourceStyle, Path], ...]
    build_formats: tuple[FontmakeOutput, ...]
    raw_variable_dir: Path
    raw_ttf_dir: Path
    raw_otf_dir: Path
    target_styles: tuple[str, ...] | None = None
    width_transform: tuple[int, int] | None = None
    production_names: bool = True
    worker_budget: int = 1


def compile_fontmake_branches(
    jobs: list[FontmakeBranchJob],
    use_processes: bool = False,
    executor: Executor | None = None,
) -> None:
    """Compile one output format for all prepared sources in parallel."""
    if not jobs:
        return
    if executor is not None:
        run_jobs(executor, _compile_fontmake_branch, jobs)
        return
    if use_processes:
        with create_process_executor(
            len(jobs), fallback_to_threads=True
        ) as process_executor:
            run_jobs(process_executor, _compile_fontmake_branch, jobs)
        return
    with create_thread_executor(len(jobs)) as thread_executor:
        run_jobs(thread_executor, _compile_fontmake_branch, jobs)


def _compiler_args(job: FontmakeBranchJob) -> str:
    args = [
        "--feature-writer None",
        "--no-generate-GDEF",
        "--no-subset",
        "--production-names" if job.production_names else "--no-production-names",
    ]
    if job.output == "variable":
        args.append("--keep-overlaps --check-compatibility")
    else:
        args.append("--overlaps-backend pathops")
    if job.output == "otf":
        args.append("--optimize-cff 2")
    args.append("--filter FlattenComponentsFilter")
    args.append("--filter DecomposeTransformedComponentsFilter")
    if job.width_transform:
        width, reference = job.width_transform
        args.append(
            f'--filter "scripts.font_ops.glyph_transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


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
    if not production_names:
        args.append("--no-production-names")
    if width_transform is not None:
        width, reference = width_transform
        args.append(
            f'--filter "scripts.font_ops.glyph_transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


def _use_windows_module_launcher(graph: Path, executable: str) -> None:
    """Bypass uv console launchers in the Windows rules emitted by gftools."""
    # Ninja wraps long commands with a dollar sign and a newline between words.
    python = subprocess.list2cmdline([executable]).replace("$", "$$")
    text = graph.read_text(encoding="utf-8")
    updated = text
    for tool_name, module_name in _WINDOWS_MODULE_LAUNCHERS:
        pattern = re.compile(
            rf"\bcmd (?:\$\n +)?/c (?:\$\n +)?{re.escape(tool_name)}(?= |$)"
        )
        updated = pattern.sub(lambda _, mod=module_name: f"{python} -m {mod}", updated)
    if updated != text:
        graph.write_text(updated, encoding="utf-8", newline="\n")


def _select_same_drive_workspace(
    preferred_workspace: Path,
    source_paths: Sequence[Path],
) -> Path:
    """Keep temporary Designspace workspaces on the same Windows drive as inputs."""
    workspace = preferred_workspace.resolve()
    source_dirs = [path.resolve().parent for path in source_paths]
    if source_dirs and any(
        workspace.drive.casefold() != src_dir.drive.casefold()
        for src_dir in source_dirs
    ):
        workspace = source_dirs[0]
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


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


def _join_ninja_lines(text: str) -> list[str]:
    joined: list[str] = []
    buffer = ""
    for raw_line in text.splitlines():
        if buffer:
            line = buffer + raw_line.lstrip()
            buffer = ""
        else:
            line = raw_line
        if line.endswith("$"):
            buffer = line[:-1]
        else:
            joined.append(line)
    if buffer:
        joined.append(buffer)
    return joined


def _extract_ninja_build_edges(
    ninja_text: str,
) -> tuple[list[tuple[str, str, list[str]]], dict[str, str]]:
    """Parse build edges (target, rule, inputs) and instance_name metadata."""
    edges: list[tuple[str, str, list[str]]] = []
    instance_names: dict[str, str] = {}
    last_target: str | None = None
    for line in _join_ninja_lines(ninja_text):
        if line.startswith("build "):
            match = re.match(r"^build\s+(.+?):\s+(\S+)\s*(.*)$", line)
            if not match:
                last_target = None
                continue
            outputs_part, rule_name, inputs_part = match.groups()
            target = outputs_part.split()[0].replace("$:", ":")
            raw_inputs = inputs_part.split("|", 1)[0].split()
            inputs = [item.replace("$:", ":") for item in raw_inputs]
            edges.append((target, rule_name, inputs))
            last_target = target
        elif last_target and line.strip().startswith("instance_name = "):
            instance_names[last_target] = line.strip().removeprefix("instance_name = ")
    return edges, instance_names


def _format_edge_label(
    target: str,
    rule_name: str,
    final_target: str,
    instance_names: Mapping[str, str],
) -> str:
    if rule_name == "instantiateUfo":
        style = instance_names.get(target) or Path(target).name.removesuffix(
            ".ufo.json"
        )
        return f"instantiateUfo (UFO: {style})"
    if rule_name.startswith("buildSTAT"):
        return "buildStat (Variable: STAT)"
    name = Path(final_target).name
    suffix = Path(final_target).suffix.lower()
    if "[wght]" in name:
        fmt = "Variable"
    elif suffix == ".ttf":
        fmt = "TTF"
    elif suffix == ".otf":
        fmt = "OTF"
    else:
        fmt = rule_name
    stem = Path(name).stem
    return f"{rule_name} ({fmt}: {stem})"


def _annotate_ninja_descriptions(graph: Path) -> dict[str, int]:
    """Attach per-target human-readable Ninja descriptions for streamed progress."""
    text = graph.read_text(encoding="utf-8")
    edges, instance_names = _extract_ninja_build_edges(text)

    # Map intermediate temp targets forward to their final output artifact path.
    downstream: dict[str, str] = {}
    for target, _rule, inputs in edges:
        for inp in inputs:
            downstream[inp] = target

    def resolve_final(node: str) -> str:
        seen: set[str] = set()
        current = node
        while current in downstream and current not in seen:
            seen.add(current)
            nxt = downstream[current]
            if nxt.endswith(".buildStatstamp"):
                break
            current = nxt
        return current

    target_desc: dict[str, str] = {}
    rule_counts: dict[str, int] = {}
    for target, rule_name, _inputs in edges:
        rule_counts[rule_name] = rule_counts.get(rule_name, 0) + 1
        final_target = resolve_final(target)
        target_desc[target] = _format_edge_label(
            target, rule_name, final_target, instance_names
        )

    out_lines: list[str] = []
    in_rule = False
    has_desc = False
    build_buf: list[str] = []
    for raw_line in text.splitlines():
        if build_buf:
            build_buf.append(raw_line)
            if not raw_line.endswith("$"):
                out_lines.extend(build_buf)
                joined = "".join(part.removesuffix("$") for part in build_buf)
                match = re.match(r"^build\s+(.+?):", joined)
                if match:
                    target = match.group(1).split()[0].replace("$:", ":")
                    desc = target_desc.get(target)
                    if desc:
                        out_lines.append(f"  maple_desc = {desc.replace('$', '$$')}")
                build_buf.clear()
            continue
        if raw_line.startswith("rule "):
            in_rule = True
            has_desc = False
            out_lines.append(raw_line)
            continue
        if in_rule and raw_line.strip().startswith("description = "):
            out_lines.append("  description = $maple_desc")
            has_desc = True
            continue
        if in_rule and not raw_line.startswith(" "):
            if not has_desc:
                out_lines.append("  description = $maple_desc")
            in_rule = False
        if raw_line.startswith("build "):
            if raw_line.endswith("$"):
                build_buf.append(raw_line)
                continue
            out_lines.append(raw_line)
            match = re.match(r"^build\s+(.+?):", raw_line)
            if match:
                target = match.group(1).split()[0].replace("$:", ":")
                desc = target_desc.get(target)
                if desc:
                    out_lines.append(f"  maple_desc = {desc.replace('$', '$$')}")
            continue
        out_lines.append(raw_line)

    graph.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")
    return rule_counts


def _select_ninja_targets(
    graph_text: str,
    *,
    build_formats: tuple[FontmakeOutput, ...],
    target_styles: tuple[str, ...] | None,
) -> list[str]:
    """Select exact Ninja targets so style filters skip unrequested static jobs."""
    if target_styles is None:
        return []
    edges, _ = _extract_ninja_build_edges(graph_text)
    style_set = set(target_styles)
    selected: list[str] = []
    has_stat_stamp = False

    for target, rule_name, _inputs in edges:
        if "variable" in build_formats and rule_name.startswith("buildSTAT"):
            selected.append(target)
            has_stat_stamp = True

    for target, _rule_name, _inputs in edges:
        name = Path(target).name
        suffix = Path(name).suffix.lower()
        parent_name = Path(target).parent.name
        if (
            "variable" in build_formats
            and not has_stat_stamp
            and parent_name == "variable"
            and "[wght]" in name
            and suffix == ".ttf"
        ):
            selected.append(target)
            continue
        if suffix not in {".ttf", ".otf"} or "[wght]" in name:
            continue
        if (
            suffix == ".ttf" and ("ttf" not in build_formats or parent_name != "ttf")
        ) or (
            suffix == ".otf" and ("otf" not in build_formats or parent_name != "otf")
        ):
            continue
        style_suffix = Path(name).stem.rsplit("-", 1)[-1]
        if style_suffix in style_set:
            selected.append(target)
    return selected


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


def _gftools_env(root: Path) -> dict[str, str]:
    env = os.environ.copy()
    for key in ("TMPDIR", "TEMP", "TMP"):
        env[key] = str(root)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path(__file__).resolve().parents[2]), env.get("PYTHONPATH", "")]
    )
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), env.get("PATH", "")]
    )
    env["PYTHONUTF8"] = "1"
    env["NINJA_STATUS"] = "[%f/%t] "
    return env


def compile_googlefonts_provider(request: GoogleFontsProviderRequest) -> None:
    """Compile requested formats through the pinned official Google Fonts provider."""
    if not request.build_formats or not request.sources:
        return
    set_log_task("gftools")
    base_config = yaml.safe_load(request.config_yaml_path.read_text(encoding="utf-8"))
    if not isinstance(base_config, dict):
        raise ValueError(f"Invalid gftools config: {request.config_yaml_path}")

    workspace = _select_same_drive_workspace(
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

        config = dict(base_config)
        config.pop("recipe", None)
        config["sources"] = staged_source_names
        config["outputDir"] = str(root / "out")
        config["vfDir"] = "$outputDir/variable"
        config["ttDir"] = "$outputDir/ttf"
        config["otDir"] = "$outputDir/otf"
        config["woffDir"] = "$outputDir/webfonts"
        config["buildVariable"] = "variable" in request.build_formats
        config["buildStatic"] = (
            "ttf" in request.build_formats or "otf" in request.build_formats
        )
        config["buildTTF"] = "ttf" in request.build_formats
        config["buildOTF"] = "otf" in request.build_formats
        config["buildWebfont"] = False
        config["autohintTTF"] = False
        config["autohintOTF"] = False
        config["buildSmallCap"] = False
        config["flattenComponents"] = True
        config["decomposeTransformedComponents"] = True
        config["extraFontmakeArgs"] = _provider_extra_fontmake_args(
            production_names=request.production_names,
            width_transform=request.width_transform,
        )
        config["extraStaticFontmakeArgs"] = (
            "--overlaps-backend pathops --optimize-cff 2"
        )
        if "stat" in config:
            config["stat"] = _sync_stat_weight_values(config["stat"], staged_docs)

        (root / "config.yaml").write_text(
            yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
        )
        env = _gftools_env(root)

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


def _compile_fontmake_branch(job: FontmakeBranchJob) -> None:
    """Minimal fallback: run a per-branch gftools recipe when provider config is absent."""
    set_log_task(job.output)
    logger.debug("gftools fallback: %s (%s)", job.output, job.source_label)
    workspace = _select_same_drive_workspace(
        job.target.parent,
        [job.designspace_path],
    )
    with tempfile.TemporaryDirectory(dir=workspace, prefix="gf-") as tmp:
        root = Path(tmp)
        source = "source.designspace"
        document = DesignSpaceDocument.fromfile(job.designspace_path)
        recipe: dict[str, list[dict[str, str]]] = {}
        outputs: dict[str, Path] = {}
        args = _compiler_args(job)
        if job.output == "variable":
            recipe["variable.ttf"] = [
                {"source": source},
                {"operation": "buildVariable", "args": args},
            ]
            outputs["variable.ttf"] = job.target
        else:
            for index, instance in enumerate(document.instances):
                name = instance.name or f"{instance.familyName} {instance.styleName}"
                if isinstance(job.interpolate, str) and not re.fullmatch(
                    job.interpolate, name
                ):
                    continue
                if not instance.lib.get("com.schriftgestaltung.export", True):
                    continue
                # Recipe arguments enter Ninja shell commands. Use local identifiers only.
                instance.name = f"instance{index}"
                instance.path = str(root / "instance_ufos" / f"instance{index}.ufo")
                target = f"instance{index}.{job.output}"
                recipe[target] = [
                    {"source": source},
                    {
                        "operation": "instantiateUfo",
                        "instance_name": instance.name,
                        "args": "--check-compatibility",
                    },
                    {
                        "operation": "buildTTF" if job.output == "ttf" else "buildOTF",
                        "args": args,
                    },
                ]
                stem = f"{instance.familyName}-{instance.styleName}".replace(" ", "")
                outputs[target] = job.target / Path(f"{stem}.{job.output}").name
        if not recipe:
            raise ValueError(f"No matching instances in {job.designspace_path}")
        document.write(root / source)
        (root / "config.yaml").write_text(
            yaml.safe_dump({"sources": [source], "recipe": recipe}), encoding="utf-8"
        )
        env = _gftools_env(root)
        for command in (
            [sys.executable, "-m", "gftools.builder", "--no-ninja", "config.yaml"],
            [sys.executable, "-m", "ninja", "-j1"],
        ):
            if os.name == "nt" and command[2] == "ninja":
                _use_windows_module_launcher(root / "build.ninja", sys.executable)
            result = subprocess.run(
                command,
                cwd=root,
                env=env,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode:
                raise RuntimeError(
                    f"gftools {job.output} failed: {result.stdout}{result.stderr}"
                )
        for name, path in outputs.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, path)


__all__ = [
    "FontmakeBranchJob",
    "FontmakeOutput",
    "GoogleFontsProviderRequest",
    "PreparedDesignspaceSource",
    "SourceStyle",
    "_apply_designspace_weight_mapping",
    "_apply_metrics_and_width_to_sources",
    "_extract_weight_axis_mapping",
    "_resolve_default_source_vertical_metric",
    "compile_fontmake_branches",
    "compile_googlefonts_provider",
    "materialize_prepared_source",
    "prepare_designspace_source",
]
