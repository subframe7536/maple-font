from __future__ import annotations

import os
import re
import shlex
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

from scripts.pipeline.compiler.ninja.parse import (
    FontmakeOutput,
    _annotate_ninja_descriptions,
    _consume_ninja_continued,
    _escape_ninja_path,
    _select_ninja_targets,
    _split_ninja_build_line,
    _split_ninja_build_sections,
)

__all__ = [
    "FontmakeOutput",
    "_annotate_ninja_descriptions",
    "_order_fvar_after_stat_stamps",
    "_rewrite_stat_postprocess_rules",
    "_select_ninja_targets",
    "_strip_implicit_ufo_filter_arg",
    "_strip_implicit_ufo_filters_from_graph",
    "_use_windows_module_launcher",
]

_WINDOWS_MODULE_LAUNCHERS: tuple[tuple[str, str], ...] = (
    ("fontmake", "fontmake"),
    ("gftools-fix-font", "gftools.scripts.fix_font"),
    ("gftools-gen-stat", "gftools.scripts.gen_stat"),
    ("gftools-gen-fvar-instances", "gftools.scripts.gen_fvar_instances"),
    ("gftools-autohint", "gftools.scripts.autohint"),
    ("fonttools", "fontTools"),
)

_SHELL_OPERATOR_RE = re.compile(r"(&&|\|\||[>|&])")
_WIN_STAT_STAMP_RE = re.compile(
    r"\bcmd\s+/c\s+gftools-gen-stat\s+(.*?)\s*&&\s*(?:echo\.|type\s+nul)\s*>\s*(.+)$"
)
_STAT_SRC_ARG_RE = re.compile(r"^--src\s+(.+)$")


def _quote_shell_arg(value: str, *, is_windows: bool) -> str:
    quoted = subprocess.list2cmdline([value]) if is_windows else shlex.quote(value)
    return quoted.replace("$", "$$")


def _strip_outer_quotes(raw: str, *, is_windows: bool = False) -> str:
    if not is_windows and len(raw) >= 2 and raw[0] in ("'", '"'):
        try:
            parts = shlex.split(raw)
        except ValueError:
            parts = []
        if len(parts) == 1:
            return parts[0]
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        return raw[1:-1]
    return raw


def _rewrite_stat_postprocess_rules(
    graph: Path,
    executable: str,
    *,
    is_windows: bool | None = None,
) -> None:
    """Rewrite buildSTAT-postprocess and buildFvarInstances to shell-free wrappers."""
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
            buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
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

        stripped = line.lstrip()
        indent = line[: len(line) - len(stripped)]

        if in_stat_rule and stripped.startswith("command = "):
            _buf, _joined, idx = _consume_ninja_continued(raw_lines, idx)
            out_lines.append(
                f"{indent}command = {quoted_python} -m scripts.pipeline.compiler.stat_stamp "
                "--gen-stat-stamp $out -- --inplace $maple_stat_args -- $in"
            )
            changed = True
            idx += 1
            continue

        if in_fvar_rule and stripped.startswith("command = "):
            _buf, _joined, idx = _consume_ninja_continued(raw_lines, idx)
            out_lines.append(
                f"{indent}command = {quoted_python} -m scripts.pipeline.compiler.stat_stamp "
                "--gen-fvar-stamp $out -- --inplace $in $maple_fvar_args"
            )
            changed = True
            idx += 1
            continue

        if in_stat_build and stripped.startswith("args = "):
            _buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            args_val = joined.lstrip().removeprefix("args = ").strip()
            src_match = _STAT_SRC_ARG_RE.match(args_val)
            if src_match:
                raw_src = _strip_outer_quotes(
                    src_match.group(1).strip().replace("$$", "$"),
                    is_windows=win,
                )
                quoted_src = _quote_shell_arg(raw_src, is_windows=win)
                out_lines.append(f"{indent}maple_stat_args = --src {quoted_src}")
            else:
                out_lines.append(f"{indent}maple_stat_args = {args_val}")
            changed = True
            idx += 1
            continue

        if in_fvar_build and stripped.startswith("args = "):
            _buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            raw_src = _strip_outer_quotes(
                joined.lstrip().removeprefix("args = ").strip().replace("$$", "$"),
                is_windows=win,
            )
            quoted_src = _quote_shell_arg(raw_src, is_windows=win)
            out_lines.append(f"{indent}maple_fvar_args = {quoted_src}")
            changed = True
            idx += 1
            continue

        if (in_stat_build or in_fvar_build) and stripped.startswith("stamp = "):
            _buf, _joined, idx = _consume_ninja_continued(raw_lines, idx)
            out_lines.append(f"{indent}stamp =")
            changed = True
            idx += 1
            continue

        out_lines.append(line)
        idx += 1

    if changed:
        graph.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")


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
                    and text[idx + 1] in ('"', "\\")
                ):
                    unquoted.append(text[idx + 1])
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


def _rewrite_windows_command_line(
    command_value: str,
    executable: str,
    *,
    has_nonempty_stamp: bool = False,
) -> str:
    """Rewrite a single joined Ninja command value safely for Windows."""
    python = subprocess.list2cmdline([executable]).replace("$", "$$")
    stat_match = _WIN_STAT_STAMP_RE.search(command_value)
    if stat_match:
        gen_stat_args = stat_match.group(1).strip()
        stamp_target = stat_match.group(2).strip()
        prefix = command_value[: stat_match.start()]
        return (
            f"{prefix}{python} -m scripts.pipeline.compiler.stat_stamp "
            f"--gen-stat-stamp {stamp_target} -- {gen_stat_args}"
        )

    has_shell_ops = bool(_SHELL_OPERATOR_RE.search(command_value)) or (
        has_nonempty_stamp and "$stamp" in command_value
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
    if has_shell_ops and updated != command_value:
        cmd_match = re.match(r"^(\s*cmd\s+)/c\s+(.+)$", updated)
        if cmd_match is not None:
            body = cmd_match.group(2)
            # cmd /c strips outer quotes when the body starts with " and contains
            # extra quotes (including from expanded $args/$stamp) or special chars.
            if body.lstrip().startswith('"') and (
                body.count('"') > 2
                or bool(re.search(r"\$(?:args|stamp)\b", body))
                or any(ch in python for ch in "&<>()@^|")
            ):
                updated = f'{cmd_match.group(1)}/s /c "{body}"'
    return updated


def _rules_with_nonempty_stamp(raw_lines: list[str]) -> set[str]:
    rules: set[str] = set()
    current_build_rule: str | None = None
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.startswith("build "):
            _buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            parsed = _split_ninja_build_line(joined)
            current_build_rule = parsed[1] if parsed is not None else None
            idx += 1
            continue
        if not line.startswith((" ", "\t")):
            current_build_rule = None
            idx += 1
            continue
        if current_build_rule is not None and line.lstrip().startswith("stamp ="):
            _buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            if joined.lstrip().removeprefix("stamp =").strip():
                rules.add(current_build_rule)
            idx += 1
            continue
        idx += 1
    return rules


def _use_windows_module_launcher(graph: Path, executable: str) -> None:
    """Bypass uv console launchers in the Windows rules emitted by gftools."""
    raw_lines = graph.read_text(encoding="utf-8").splitlines()
    stamp_rules = _rules_with_nonempty_stamp(raw_lines)
    out_lines: list[str] = []
    current_rule: str | None = None
    idx = 0
    changed = False
    while idx < len(raw_lines):
        line = raw_lines[idx]
        if line.startswith("rule "):
            current_rule = line.removeprefix("rule ").strip()
            out_lines.append(line)
            idx += 1
            continue
        if not line.startswith((" ", "\t")):
            current_rule = None
        if line.lstrip().startswith("command = "):
            indent = line[: len(line) - len(line.lstrip())]
            buf, joined, idx = _consume_ninja_continued(raw_lines, idx)
            value = joined.lstrip().removeprefix("command = ")
            rewritten = _rewrite_windows_command_line(
                value,
                executable,
                has_nonempty_stamp=current_rule in stamp_rules,
            )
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
