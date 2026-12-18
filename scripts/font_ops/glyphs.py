from __future__ import annotations

import os
import re
import shlex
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
    ("gftools-gen-fvar-instances", "gftools.scripts.gen_fvar_instances"),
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
    args.append("--production-names" if production_names else "--no-production-names")
    if width_transform is not None:
        width, reference = width_transform
        args.append(
            f'--filter "scripts.font_ops.glyph_transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


_SHELL_OPERATOR_RE = re.compile(r"(&&|\|\||[>|&])")
_WIN_STAT_STAMP_RE = re.compile(
    r"\bcmd\s+/c\s+gftools-gen-stat\s+(.*?)\s*&&\s*(?:echo\.|type\s+nul)\s*>\s*(.+)$"
)
_STAT_SRC_ARG_RE = re.compile(r"^--src\s+(.+)$")


def _quote_shell_arg(value: str, *, is_windows: bool) -> str:
    quoted = subprocess.list2cmdline([value]) if is_windows else shlex.quote(value)
    return quoted.replace("$", "$$")


def _rewrite_stat_postprocess_rules(
    graph: Path,
    executable: str,
    *,
    is_windows: bool | None = None,
) -> None:
    """Rewrite buildSTAT-postprocess to the shell-free wrapper with quoted --src."""
    win = os.name == "nt" if is_windows is None else is_windows
    quoted_python = _quote_shell_arg(executable, is_windows=win)
    raw_lines = graph.read_text(encoding="utf-8").splitlines()
    out_lines: list[str] = []
    idx = 0
    changed = False
    in_stat_rule = False
    in_fvar_rule = False
    in_stat_build = False
    in_fvar_build = False

    def _consume_continued(start_idx: int) -> tuple[list[str], str, int]:
        buf = [raw_lines[start_idx]]
        cur = start_idx
        while buf[-1].endswith("$") and cur + 1 < len(raw_lines):
            cur += 1
            buf.append(raw_lines[cur])
        joined = "".join(
            part.removesuffix("$") if i == 0 else part.lstrip().removesuffix("$")
            for i, part in enumerate(buf)
        )
        return buf, joined, cur

    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.startswith("rule "):
            stripped_rule = line.strip()
            in_stat_rule = stripped_rule == "rule buildSTAT-postprocess"
            in_fvar_rule = stripped_rule == "rule buildFvarInstances"
            in_stat_build = False
            in_fvar_build = False
            out_lines.append(line)
            idx += 1
            continue
        if line.startswith("build "):
            in_stat_rule = False
            in_fvar_rule = False
            buf, joined, idx = _consume_continued(idx)
            parsed = _split_ninja_build_line(joined)
            in_stat_build = parsed is not None and parsed[1] == "buildSTAT-postprocess"
            in_fvar_build = parsed is not None and parsed[1] == "buildFvarInstances"
            out_lines.extend(buf)
            idx += 1
            continue
        if not line.startswith((" ", "\t")):
            in_stat_rule = False
            in_fvar_rule = False
            in_stat_build = False
            in_fvar_build = False
            out_lines.append(line)
            idx += 1
            continue

        if in_stat_rule and line.lstrip().startswith("command = "):
            indent = line[: len(line) - len(line.lstrip())]
            _buf, _joined, idx = _consume_continued(idx)
            out_lines.append(
                f"{indent}command = {quoted_python} -m scripts.font_ops.glyphs "
                "--gen-stat-stamp $out -- --inplace $maple_stat_args -- $in"
            )
            changed = True
            idx += 1
            continue

        if in_fvar_rule and line.lstrip().startswith("command = "):
            indent = line[: len(line) - len(line.lstrip())]
            _buf, _joined, idx = _consume_continued(idx)
            out_lines.append(
                f"{indent}command = {quoted_python} -m scripts.font_ops.glyphs "
                "--gen-fvar-stamp $out -- --inplace $in $maple_fvar_args"
            )
            changed = True
            idx += 1
            continue

        if in_stat_build and line.lstrip().startswith("args = "):
            indent = line[: len(line) - len(line.lstrip())]
            _buf, joined, idx = _consume_continued(idx)
            args_val = joined.lstrip().removeprefix("args = ").strip()
            src_match = _STAT_SRC_ARG_RE.match(args_val)
            if src_match:
                raw_src = src_match.group(1).strip().replace("$$", "$")
                if (
                    len(raw_src) >= 2
                    and raw_src[0] == raw_src[-1]
                    and raw_src[0] in ("'", '"')
                ):
                    raw_src = raw_src[1:-1]
                quoted_src = _quote_shell_arg(raw_src, is_windows=win)
                out_lines.append(f"{indent}maple_stat_args = --src {quoted_src}")
            else:
                out_lines.append(f"{indent}maple_stat_args = {args_val}")
            changed = True
            idx += 1
            continue

        if in_fvar_build and line.lstrip().startswith("args = "):
            indent = line[: len(line) - len(line.lstrip())]
            _buf, joined, idx = _consume_continued(idx)
            raw_src = joined.lstrip().removeprefix("args = ").strip().replace("$$", "$")
            if (
                len(raw_src) >= 2
                and raw_src[0] == raw_src[-1]
                and raw_src[0] in ("'", '"')
            ):
                raw_src = raw_src[1:-1]
            quoted_src = _quote_shell_arg(raw_src, is_windows=win)
            out_lines.append(f"{indent}maple_fvar_args = {quoted_src}")
            changed = True
            idx += 1
            continue

        if (in_stat_build or in_fvar_build) and line.lstrip().startswith("stamp = "):
            indent = line[: len(line) - len(line.lstrip())]
            _buf, _joined, idx = _consume_continued(idx)
            out_lines.append(f"{indent}stamp =")
            changed = True
            idx += 1
            continue

        out_lines.append(line)
        idx += 1

    if changed:
        graph.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")


def _escape_ninja_path(value: str) -> str:
    """Escape a path token for Ninja build lines ($$, $ , $:)."""
    return value.replace("$", "$$").replace(" ", "$ ").replace(":", "$:")


def _split_ninja_build_sections(
    line: str,
) -> tuple[list[str], str, list[str], list[str], list[str]] | None:
    """Parse a joined Ninja build line into outputs, rule, explicit, implicit, order-only."""
    if not line.startswith("build "):
        return None
    rest = line[len("build ") :]
    colon_idx = -1
    idx = 0
    length = len(rest)
    while idx < length:
        ch = rest[idx]
        if ch == "$" and idx + 1 < length:
            idx += 2
            continue
        if ch == ":":
            colon_idx = idx
            break
        idx += 1
    if colon_idx < 0:
        return None
    raw_outputs = _split_ninja_tokens(rest[:colon_idx])
    outputs: list[str] = []
    for tok in raw_outputs:
        if tok == "|":
            break
        outputs.append(tok)
    if not outputs:
        return None
    rhs_tokens = _split_ninja_tokens(rest[colon_idx + 1 :])
    if not rhs_tokens:
        return None
    rule_name = rhs_tokens[0]
    explicit_inputs: list[str] = []
    implicit_inputs: list[str] = []
    order_only_inputs: list[str] = []
    bucket = explicit_inputs
    for tok in rhs_tokens[1:]:
        if tok == "|":
            bucket = implicit_inputs
            continue
        if tok == "||":
            bucket = order_only_inputs
            continue
        bucket.append(tok)
    return outputs, rule_name, explicit_inputs, implicit_inputs, order_only_inputs


def _consume_ninja_continued(
    raw_lines: Sequence[str],
    start_idx: int,
) -> tuple[list[str], str, int]:
    buf = [raw_lines[start_idx]]
    cur = start_idx
    while buf[-1].endswith("$") and cur + 1 < len(raw_lines):
        cur += 1
        buf.append(raw_lines[cur])
    joined = "".join(
        part.removesuffix("$") if i == 0 else part.lstrip().removesuffix("$")
        for i, part in enumerate(buf)
    )
    return buf, joined, cur


def _order_fvar_after_stat_stamps(graph: Path) -> None:
    """Ensure every buildFvarInstances stamp waits on matching family STAT stamps.

    gftools.builder can emit an upright buildFvarInstances edge without an ordering
    edge to buildSTAT-postprocess even though both mutate the same variable font
    in-place. Adding missing STAT stamps as Ninja order-only dependencies (``||``)
    prevents concurrent writes without polluting ``$in``, duplicating existing deps,
    or introducing cycles.
    """
    raw_lines = graph.read_text(encoding="utf-8").splitlines()
    vf_to_stat_stamps: dict[str, list[str]] = {}
    stat_deps: dict[str, set[str]] = {}

    idx = 0
    while idx < len(raw_lines):
        if raw_lines[idx].startswith("build "):
            _buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            parsed = _split_ninja_build_sections(joined)
            if parsed is not None:
                outputs, rule_name, explicit, implicit, order_only = parsed
                if rule_name == "buildSTAT-postprocess":
                    stamp = outputs[0]
                    stat_deps[stamp] = set(explicit) | set(implicit) | set(order_only)
                    for vf in explicit:
                        vf_to_stat_stamps.setdefault(vf, [])
                        if stamp not in vf_to_stat_stamps[vf]:
                            vf_to_stat_stamps[vf].append(stamp)
        idx += 1

    if not vf_to_stat_stamps:
        return

    out_lines: list[str] = []
    changed = False
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.startswith("build "):
            buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            parsed = _split_ninja_build_sections(joined)
            if parsed is not None and parsed[1] == "buildFvarInstances":
                outputs, _rule_name, explicit, implicit, order_only = parsed
                fvar_targets = set(outputs)
                existing_deps = set(explicit) | set(implicit) | set(order_only)
                needed_stamps: list[str] = []
                for inp in explicit:
                    for stamp in vf_to_stat_stamps.get(inp, ()):
                        if (
                            stamp in fvar_targets
                            or stamp in existing_deps
                            or stamp in needed_stamps
                            or bool(fvar_targets & stat_deps.get(stamp, set()))
                        ):
                            continue
                        needed_stamps.append(stamp)
                if needed_stamps:
                    escaped = " ".join(_escape_ninja_path(s) for s in needed_stamps)
                    if order_only or " || " in joined or joined.endswith(" ||"):
                        updated_line = f"{joined} {escaped}"
                    else:
                        updated_line = f"{joined} || {escaped}"
                    out_lines.append(updated_line)
                    changed = True
                    idx += 1
                    continue
            out_lines.extend(buf)
            idx += 1
            continue
        out_lines.append(line)
        idx += 1

    if changed:
        graph.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")


def _scan_shell_arg_tokens(text: str) -> list[tuple[int, int, str]]:
    """Scan whitespace-delimited tokens preserving quotes and Windows backslashes."""
    tokens: list[tuple[int, int, str]] = []
    idx = 0
    length = len(text)
    while idx < length:
        while idx < length and text[idx].isspace():
            idx += 1
        if idx >= length:
            break
        start = idx
        unquoted: list[str] = []
        quote: str | None = None
        while idx < length:
            ch = text[idx]
            if quote is not None:
                if ch == quote:
                    quote = None
                elif (
                    quote == '"'
                    and ch == "\\"
                    and idx + 1 < length
                    and text[idx + 1] == '"'
                ):
                    unquoted.append('"')
                    idx += 1
                else:
                    unquoted.append(ch)
                idx += 1
                continue
            if ch.isspace():
                break
            if ch in ("'", '"'):
                quote = ch
                idx += 1
                continue
            unquoted.append(ch)
            idx += 1
        tokens.append((start, idx, "".join(unquoted)))
    return tokens


def _strip_implicit_ufo_filter_arg(args_value: str) -> str:
    """Remove standalone ``--filter ...`` (implicit UFO lib.plist filters) only."""
    tokens = _scan_shell_arg_tokens(args_value)
    kept: list[str] = []
    idx = 0
    while idx < len(tokens):
        start, end, unquoted = tokens[idx]
        if (
            unquoted == "--filter"
            and idx + 1 < len(tokens)
            and tokens[idx + 1][2] == "..."
        ):
            idx += 2
            continue
        if unquoted == "--filter=...":
            idx += 1
            continue
        kept.append(args_value[start:end])
        idx += 1
    return " ".join(kept)


def _strip_implicit_ufo_filters_from_graph(graph: Path) -> None:
    """Strip gftools' hardcoded standalone ``--filter ...`` on Fontmake edges only."""
    raw_lines = graph.read_text(encoding="utf-8").splitlines()
    fontmake_rules: set[str] = set()
    current_rule: str | None = None
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.startswith("rule "):
            current_rule = line.removeprefix("rule ").strip()
            idx += 1
            continue
        if not line.startswith((" ", "\t")):
            current_rule = None
            idx += 1
            continue
        if current_rule is not None and line.lstrip().startswith("command = "):
            _buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            if re.search(r"\bfontmake\b", joined):
                fontmake_rules.add(current_rule)
            idx += 1
            continue
        idx += 1

    if not fontmake_rules:
        return

    out_lines: list[str] = []
    changed = False
    in_fontmake_build = False
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.startswith("build "):
            buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            parsed = _split_ninja_build_line(joined)
            in_fontmake_build = parsed is not None and parsed[1] in fontmake_rules
            out_lines.extend(buf)
            idx += 1
            continue
        if not line.startswith((" ", "\t")):
            in_fontmake_build = False
            out_lines.append(line)
            idx += 1
            continue
        if in_fontmake_build and line.lstrip().startswith("args = "):
            indent = line[: len(line) - len(line.lstrip())]
            buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            args_val = joined.lstrip().removeprefix("args = ")
            cleaned = _strip_implicit_ufo_filter_arg(args_val)
            if cleaned != args_val.strip():
                out_lines.append(f"{indent}args = {cleaned}")
                changed = True
            else:
                out_lines.extend(buf)
            idx += 1
            continue
        out_lines.append(line)
        idx += 1

    if changed:
        graph.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")


def _rewrite_windows_command_line(command_value: str, executable: str) -> str:
    """Rewrite a single joined Ninja command value safely for Windows."""
    python = subprocess.list2cmdline([executable]).replace("$", "$$")
    stat_match = _WIN_STAT_STAMP_RE.search(command_value)
    if stat_match:
        gen_stat_args = stat_match.group(1).strip()
        stamp_target = stat_match.group(2).strip()
        prefix = command_value[: stat_match.start()]
        return (
            f"{prefix}{python} -m scripts.font_ops.glyphs "
            f"--gen-stat-stamp {stamp_target} -- {gen_stat_args}"
        )

    has_shell_ops = (
        bool(_SHELL_OPERATOR_RE.search(command_value)) or "$stamp" in command_value
    )
    updated = command_value
    for tool_name, module_name in _WINDOWS_MODULE_LAUNCHERS:
        if has_shell_ops:
            # Preserve cmd /c when shell operators (&&, ||, >, |, &) are present.
            pattern = re.compile(rf"(\bcmd\s+/c\s+){re.escape(tool_name)}(?= |$)")
            updated = pattern.sub(
                lambda m, mod=module_name: f"{m.group(1)}{python} -m {mod}",
                updated,
            )
        else:
            pattern = re.compile(rf"\bcmd\s+/c\s+{re.escape(tool_name)}(?= |$)")
            updated = pattern.sub(
                lambda _, mod=module_name: f"{python} -m {mod}",
                updated,
            )
    return updated


def _use_windows_module_launcher(graph: Path, executable: str) -> None:
    """Bypass uv console launchers in the Windows rules emitted by gftools."""
    text = graph.read_text(encoding="utf-8")
    raw_lines = text.splitlines()
    out_lines: list[str] = []
    idx = 0
    changed = False
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.lstrip().startswith("command = "):
            indent = line[: len(line) - len(line.lstrip())]
            buf = [line]
            while buf[-1].endswith("$") and idx + 1 < len(raw_lines):
                idx += 1
                buf.append(raw_lines[idx])
            joined = "".join(
                part.removesuffix("$") if i == 0 else part.lstrip().removesuffix("$")
                for i, part in enumerate(buf)
            )
            value = joined.lstrip().removeprefix("command = ")
            rewritten = _rewrite_windows_command_line(value, executable)
            if rewritten != value:
                out_lines.append(f"{indent}command = {rewritten}")
                changed = True
            else:
                out_lines.extend(buf)
        else:
            out_lines.append(line)
        idx += 1
    if changed:
        graph.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")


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


def _unescape_ninja_token(token: str) -> str:
    """Unescape Ninja lexical escapes ($$, $ , $:)."""
    out: list[str] = []
    idx = 0
    length = len(token)
    while idx < length:
        ch = token[idx]
        if ch == "$" and idx + 1 < length:
            nxt = token[idx + 1]
            if nxt in ("$", " ", ":"):
                out.append(nxt)
                idx += 2
                continue
        out.append(ch)
        idx += 1
    return "".join(out)


def _split_ninja_tokens(segment: str) -> list[str]:
    """Split a Ninja token list on unescaped whitespace and unescape each token."""
    tokens: list[str] = []
    current: list[str] = []
    idx = 0
    length = len(segment)
    while idx < length:
        ch = segment[idx]
        if ch == "$" and idx + 1 < length:
            current.append(ch)
            current.append(segment[idx + 1])
            idx += 2
            continue
        if ch.isspace():
            if current:
                tokens.append(_unescape_ninja_token("".join(current)))
                current.clear()
            idx += 1
            continue
        current.append(ch)
        idx += 1
    if current:
        tokens.append(_unescape_ninja_token("".join(current)))
    return tokens


def _split_ninja_build_line(line: str) -> tuple[list[str], str, list[str]] | None:
    """Parse a joined Ninja `build ...: rule ...` line respecting `$` escapes."""
    if not line.startswith("build "):
        return None
    rest = line[len("build ") :]
    colon_idx = -1
    idx = 0
    length = len(rest)
    while idx < length:
        ch = rest[idx]
        if ch == "$" and idx + 1 < length:
            idx += 2
            continue
        if ch == ":":
            colon_idx = idx
            break
        idx += 1
    if colon_idx < 0:
        return None
    raw_outputs = _split_ninja_tokens(rest[:colon_idx])
    outputs: list[str] = []
    for tok in raw_outputs:
        if tok == "|":
            break
        outputs.append(tok)
    if not outputs:
        return None
    rhs_tokens = _split_ninja_tokens(rest[colon_idx + 1 :])
    if not rhs_tokens:
        return None
    rule_name = rhs_tokens[0]
    inputs: list[str] = []
    for tok in rhs_tokens[1:]:
        if tok in ("|", "||"):
            break
        inputs.append(tok)
    return outputs, rule_name, inputs


def _extract_ninja_build_edges(
    ninja_text: str,
) -> tuple[list[tuple[str, str, list[str]]], dict[str, str]]:
    """Parse build edges (target, rule, inputs) and instance_name metadata."""
    edges: list[tuple[str, str, list[str]]] = []
    instance_names: dict[str, str] = {}
    last_target: str | None = None
    for line in _join_ninja_lines(ninja_text):
        if line.startswith("build "):
            parsed = _split_ninja_build_line(line)
            if parsed is None:
                last_target = None
                continue
            outputs, rule_name, inputs = parsed
            target = outputs[0]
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
    if rule_name.startswith("buildFvarInstances"):
        return "buildFvarInstances (Variable: fvar)"
    norm = final_target.replace("\\", "/")
    name = norm.rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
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
            if nxt.endswith((".buildStatstamp", ".buildFvarInstancesstamp")):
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
                joined = "".join(
                    part.removesuffix("$")
                    if i == 0
                    else part.lstrip().removesuffix("$")
                    for i, part in enumerate(build_buf)
                )
                parsed = _split_ninja_build_line(joined)
                if parsed is not None:
                    target = parsed[0][0]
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
            parsed = _split_ninja_build_line(raw_line)
            if parsed is not None:
                target = parsed[0][0]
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
    """Select exact Ninja targets so style filters never silently build everything."""
    if target_styles is None:
        return []
    edges, _ = _extract_ninja_build_edges(graph_text)
    style_set = set(target_styles)
    selected: list[str] = []
    has_stat_stamp = False
    found_variable = False
    found_static: dict[str, set[str]] = {
        fmt: set() for fmt in ("ttf", "otf") if fmt in build_formats
    }

    fvar_stamps = [
        target
        for target, rule_name, _inputs in edges
        if "variable" in build_formats and rule_name.startswith("buildFvarInstances")
    ]
    if fvar_stamps:
        selected.extend(fvar_stamps)
        has_stat_stamp = True
        found_variable = True
    for target, rule_name, _inputs in edges:
        if "variable" in build_formats and rule_name.startswith("buildSTAT"):
            selected.append(target)
            has_stat_stamp = True
            found_variable = True

    for target, _rule_name, _inputs in edges:
        parts = target.replace("\\", "/").rsplit("/", 2)
        name = parts[-1]
        parent_name = parts[-2] if len(parts) >= 2 else ""
        suffix = Path(name).suffix.lower()
        if (
            "variable" in build_formats
            and not has_stat_stamp
            and parent_name == "variable"
            and "[wght]" in name
            and suffix == ".ttf"
        ):
            selected.append(target)
            found_variable = True
            continue
        if suffix not in {".ttf", ".otf"} or "[wght]" in name:
            continue
        fmt = suffix.removeprefix(".")
        if fmt not in found_static or parent_name != fmt:
            continue
        style_suffix = Path(name).stem.rsplit("-", 1)[-1]
        if style_suffix in style_set:
            selected.append(target)
            found_static[fmt].add(style_suffix)

    missing: list[str] = []
    if "variable" in build_formats and not found_variable:
        missing.append("variable")
    for fmt, matched_styles in found_static.items():
        missing.extend(
            f"{fmt}:{style}" for style in target_styles if style not in matched_styles
        )
    if missing or not selected:
        raise RuntimeError(
            "Failed to resolve expected gftools Ninja targets "
            f"(formats={build_formats}, styles={target_styles}, missing={missing})"
        )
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


def _run_gen_stat_with_stamp(argv: Sequence[str]) -> int:
    """Run gftools postprocess tool and touch the Ninja stamp file without a shell."""
    if (
        len(argv) < 4
        or argv[0] not in {"--gen-stat-stamp", "--gen-fvar-stamp"}
        or argv[2] != "--"
    ):
        raise SystemExit(
            "Usage: python -m scripts.font_ops.glyphs "
            "{--gen-stat-stamp|--gen-fvar-stamp} <stamp> -- <args>"
        )
    mode = argv[0]
    stamp_path = Path(argv[1])
    tool_args = list(argv[3:])
    if mode == "--gen-stat-stamp":
        from gftools.scripts import gen_stat

        old_argv = sys.argv
        sys.argv = ["gftools-gen-stat", *tool_args]
        try:
            gen_stat.main()
        finally:
            sys.argv = old_argv
    else:
        from gftools.scripts import gen_fvar_instances

        gen_fvar_instances.main(tool_args)
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    stamp_path.write_text("", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_gen_stat_with_stamp(sys.argv[1:]))
