from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

FontmakeOutput = Literal["variable", "ttf", "otf"]


def _escape_ninja_path(value: str) -> str:
    """Escape a path token for Ninja build lines ($$, $ , $:)."""
    return value.replace("$", "$$").replace(" ", "$ ").replace(":", "$:")


def _has_ninja_continuation(line: str) -> bool:
    """Return True only when a line ends with an odd number of '$' characters."""
    trailing = len(line) - len(line.rstrip("$"))
    return trailing % 2 == 1


def _consume_ninja_continued(
    raw_lines: Sequence[str],
    start_idx: int,
) -> tuple[list[str], str, int]:
    buf = [raw_lines[start_idx]]
    cur = start_idx
    while _has_ninja_continuation(buf[-1]) and cur + 1 < len(raw_lines):
        cur += 1
        buf.append(raw_lines[cur])
    joined = "".join(
        part[:-1] if _has_ninja_continuation(part) else part
        for i, raw in enumerate(buf)
        for part in (raw if i == 0 else raw.lstrip(),)
    )
    return buf, joined, cur


def _join_ninja_lines(text: str) -> list[str]:
    joined: list[str] = []
    buffer = ""
    for raw_line in text.splitlines():
        if buffer:
            line = buffer + raw_line.lstrip()
            buffer = ""
        else:
            line = raw_line
        if _has_ninja_continuation(line):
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


def _split_ninja_build_line(line: str) -> tuple[list[str], str, list[str]] | None:
    """Parse a joined Ninja `build ...: rule ...` line respecting `$` escapes."""
    parsed = _split_ninja_build_sections(line)
    if parsed is None:
        return None
    outputs, rule_name, explicit_inputs, _implicit, _order_only = parsed
    return outputs, rule_name, explicit_inputs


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
    skip_desc_continuation = False
    build_buf: list[str] = []
    for raw_line in text.splitlines():
        if skip_desc_continuation:
            if not _has_ninja_continuation(raw_line):
                skip_desc_continuation = False
            continue
        if build_buf:
            build_buf.append(raw_line)
            if not _has_ninja_continuation(raw_line):
                out_lines.extend(build_buf)
                joined = "".join(
                    part[:-1] if _has_ninja_continuation(part) else part
                    for i, raw in enumerate(build_buf)
                    for part in (raw if i == 0 else raw.lstrip(),)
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
            if _has_ninja_continuation(raw_line):
                skip_desc_continuation = True
            continue
        if in_rule and not raw_line.startswith((" ", "\t")):
            if not has_desc:
                out_lines.append("  description = $maple_desc")
            in_rule = False
        if raw_line.startswith("build "):
            if _has_ninja_continuation(raw_line):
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

    if in_rule and not has_desc:
        out_lines.append("  description = $maple_desc")
    if build_buf:
        out_lines.extend(build_buf)
        joined = "".join(
            part[:-1] if _has_ninja_continuation(part) else part
            for i, raw in enumerate(build_buf)
            for part in (raw if i == 0 else raw.lstrip(),)
        )
        parsed = _split_ninja_build_line(joined)
        if parsed is not None:
            desc = target_desc.get(parsed[0][0])
            if desc:
                out_lines.append(f"  maple_desc = {desc.replace('$', '$$')}")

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
