#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, cast

try:
    import resource
except ImportError:  # pragma: no cover - Windows has no resource module
    resource = None  # type: ignore[assignment]

import uharfbuzz as hb
import yaml
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen

from scripts.font_ops.fonttools import MetaTable, TTFont, load_font, save_font_atomic
from scripts.font_ops.metadata import set_meta_table

PINNED_PACKAGES: tuple[str, ...] = (
    "gftools",
    "fonttools",
    "fontmake",
    "ufo2ft",
    "ninja",
    "skia-pathops",
    "ttfautohint-py",
    "fontbakery",
    "uharfbuzz",
)

KEY_NAME_IDS: tuple[int, ...] = (1, 2, 4, 5, 6, 16, 17, 25)
HINT_TABLES: tuple[str, ...] = ("cvt ", "fpgm", "gasp", "prep")
SHAPING_SAMPLE = "-> => != === <= >= Hello 0123 Привет Ω"
DEFAULT_LEGACY_REF = "ca6ddbae9fddddb5ab906352ee35752ac8e9f420"
DEFAULT_PRE_PROVIDER_REF = "972fb52cac7266522d43af048957b08a6d20b70d"


@dataclass(frozen=True)
class NinjaGraphSummary:
    total_edges: int
    rule_counts: dict[str, int]
    rules: dict[str, str]
    target_to_rule: dict[str, str]
    sample_args_by_rule: dict[str, str]


@dataclass(frozen=True)
class OperationTiming:
    count: int
    total_ms: int
    min_ms: int
    max_ms: int


@dataclass
class RunMeasurement:
    mode: str
    source_origin: str
    git_sha: str
    worker_budget: int
    wall_seconds: float
    child_user_seconds: float | None
    child_system_seconds: float | None
    output_counts: dict[str, int] = field(default_factory=dict)
    output_files: dict[str, list[str]] = field(default_factory=dict)
    graph_edges: int = 0
    rule_counts: dict[str, int] = field(default_factory=dict)
    operation_timings_ms: dict[str, dict[str, int]] = field(default_factory=dict)
    phase_timings_seconds: dict[str, float] = field(default_factory=dict)
    cache_summary: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _git_output(repo_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_tree(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(_sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _package_version(pkg: str) -> str:
    try:
        return importlib.metadata.version(pkg)
    except importlib.metadata.PackageNotFoundError:
        return "missing"


def fingerprint_sources(source_dir: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for rel in (
        "config.yaml",
        "MapleMono.designspace",
        "MapleMono-Italic.designspace",
    ):
        path = source_dir / rel
        if path.is_file():
            pins[rel] = _sha256_file(path)
    for ufo_dir in sorted(source_dir.glob("*.ufo")):
        if ufo_dir.is_dir():
            pins[ufo_dir.name] = _sha256_tree(ufo_dir)
    return pins


def collect_environment_info(repo_root: Path, worker_budget: int) -> dict[str, Any]:
    return {
        "head_sha": _git_output(repo_root, "rev-parse", "HEAD"),
        "variable_sha": _git_output(repo_root, "rev-parse", "origin/variable"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "worker_budget": worker_budget,
        "packages": {pkg: _package_version(pkg) for pkg in PINNED_PACKAGES},
        "worktree_sources_sha256": fingerprint_sources(repo_root / "sources"),
    }


def _join_ninja_continuations(text: str) -> list[str]:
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
    out: list[str] = []
    idx = 0
    length = len(token)
    while idx < length:
        ch = token[idx]
        if ch == "$" and idx + 1 < length and token[idx + 1] in ("$", " ", ":"):
            out.append(token[idx + 1])
            idx += 2
            continue
        out.append(ch)
        idx += 1
    return "".join(out)


def _split_ninja_tokens(segment: str) -> list[str]:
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


def _parse_build_line(line: str) -> tuple[list[str], str, list[str]] | None:
    if not line.startswith("build "):
        return None
    rest = line[len("build ") :]
    colon_idx = -1
    idx = 0
    length = len(rest)
    while idx < length:
        if rest[idx] == "$" and idx + 1 < length:
            idx += 2
            continue
        if rest[idx] == ":":
            colon_idx = idx
            break
        idx += 1
    if colon_idx < 0:
        return None
    outputs: list[str] = []
    for tok in _split_ninja_tokens(rest[:colon_idx]):
        if tok == "|":
            break
        outputs.append(tok)
    rhs = _split_ninja_tokens(rest[colon_idx + 1 :])
    if not outputs or not rhs:
        return None
    inputs: list[str] = []
    for tok in rhs[1:]:
        if tok in ("|", "||"):
            break
        inputs.append(tok)
    return outputs, rhs[0], inputs


def parse_ninja_graph(ninja_text: str) -> NinjaGraphSummary:
    lines = _join_ninja_continuations(ninja_text)
    rules: dict[str, str] = {}
    rule_counts: dict[str, int] = defaultdict(int)
    target_to_rule: dict[str, str] = {}
    sample_args_by_rule: dict[str, str] = {}

    current_rule: str | None = None
    current_build_rule: str | None = None
    for line in lines:
        if line.startswith("rule "):
            current_rule = line.split()[1]
            current_build_rule = None
            continue
        if line.startswith("build "):
            current_rule = None
            parsed = _parse_build_line(line)
            if parsed is None:
                current_build_rule = None
                continue
            outputs, rule_name, _inputs = parsed
            rule_counts[rule_name] += 1
            current_build_rule = rule_name
            for target in outputs:
                target_to_rule[target] = rule_name
            continue
        if current_rule and line.strip().startswith("command = "):
            rules[current_rule] = line.strip().removeprefix("command = ")
        elif (
            current_build_rule
            and current_build_rule not in sample_args_by_rule
            and line.strip().startswith("args = ")
        ):
            sample_args_by_rule[current_build_rule] = line.strip().removeprefix(
                "args = "
            )

    return NinjaGraphSummary(
        total_edges=sum(rule_counts.values()),
        rule_counts=dict(sorted(rule_counts.items())),
        rules=rules,
        target_to_rule=target_to_rule,
        sample_args_by_rule=sample_args_by_rule,
    )


def parse_ninja_log(
    log_text: str,
    target_to_rule: dict[str, str],
) -> dict[str, OperationTiming]:
    durations_by_rule: dict[str, list[int]] = defaultdict(list)
    for line in log_text.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        try:
            start_ms = int(parts[0])
            end_ms = int(parts[1])
        except ValueError:
            continue
        target = parts[3]
        rule = target_to_rule.get(target, "unknown")
        durations_by_rule[rule].append(max(0, end_ms - start_ms))

    summary: dict[str, OperationTiming] = {}
    for rule, durations in sorted(durations_by_rule.items()):
        summary[rule] = OperationTiming(
            count=len(durations),
            total_ms=sum(durations),
            min_ms=min(durations),
            max_ms=max(durations),
        )
    return summary


def _measure_child_cpu() -> tuple[float, float] | None:
    if resource is None:
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime, usage.ru_stime


def _apply_legacy_meta(output_root: Path) -> tuple[int, float]:
    t0 = time.perf_counter()
    updated = 0
    for subdir in ("variable", "ttf", "otf", "webfonts"):
        directory = output_root / subdir
        if not directory.is_dir():
            continue
        for font_path in sorted(directory.iterdir()):
            if font_path.suffix not in {".ttf", ".otf", ".woff2"}:
                continue
            font = load_font(font_path)
            try:
                set_meta_table(font, "Latn", "Latn, Cyrl, Grek")
                save_font_atomic(font, font_path)
                updated += 1
            finally:
                font.close()
    return updated, time.perf_counter() - t0


def _collect_output_inventory(
    out_dir: Path,
    subdirs: tuple[str, ...],
) -> tuple[dict[str, int], dict[str, list[str]]]:
    counts: dict[str, int] = {}
    files: dict[str, list[str]] = {}
    for sub in subdirs:
        sub_dir = out_dir / sub
        if sub_dir.is_dir():
            names = sorted(p.name for p in sub_dir.iterdir() if p.is_file())
            counts[sub] = len(names)
            files[sub] = names
    return counts, files


def _run_gftools_from_sources(
    repo_root: Path,
    source_tree: Path,
    work_dir: Path,
    *,
    mode: str,
    source_origin: str,
    git_sha: str,
    worker_budget: int,
    build_webfont: bool,
    autohint_ttf: bool,
    styles: list[str] | None = None,
) -> tuple[RunMeasurement, Path]:
    shutil.rmtree(work_dir, ignore_errors=True)
    src_dir = work_dir / "sources"
    out_dir = work_dir / "fonts"
    shutil.copytree(source_tree, src_dir, symlinks=True)

    config = yaml.safe_load((src_dir / "config.yaml").read_text(encoding="utf-8"))
    config["outputDir"] = str(out_dir)
    config["buildWebfont"] = build_webfont
    config["autohintTTF"] = autohint_ttf
    (src_dir / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
    )

    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), env.get("PATH", "")]
    )
    env["PYTHONPATH"] = os.pathsep.join([str(repo_root), env.get("PYTHONPATH", "")])

    cpu0 = _measure_child_cpu()
    wall_start = time.perf_counter()

    gen_start = time.perf_counter()
    gen_res = subprocess.run(
        [sys.executable, "-m", "gftools.builder", "--no-ninja", "config.yaml"],
        cwd=src_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    gen_seconds = time.perf_counter() - gen_start
    if gen_res.returncode != 0:
        raise RuntimeError(
            f"gftools.builder --no-ninja failed ({mode}): {gen_res.stdout}{gen_res.stderr}"
        )

    ninja_path = src_dir / "build.ninja"
    graph = parse_ninja_graph(ninja_path.read_text(encoding="utf-8"))

    ninja_targets: list[str] = []
    if styles is not None:
        style_set = set(styles)
        for target, rule in graph.target_to_rule.items():
            parts = target.replace("\\", "/").rsplit("/", 2)
            name = parts[-1]
            parent = parts[-2] if len(parts) >= 2 else ""
            if rule.startswith("buildSTAT"):
                ninja_targets.append(target)
                continue
            if parent in {"ttf", "otf", "webfonts"} and name.endswith(
                (".ttf", ".otf", ".woff2")
            ):
                if "[wght]" in name:
                    ninja_targets.append(target)
                    continue
                style_suffix = Path(name).stem.rsplit("-", 1)[-1]
                if style_suffix in style_set:
                    ninja_targets.append(target)

    ninja_start = time.perf_counter()
    ninja_res = subprocess.run(
        [sys.executable, "-m", "ninja", f"-j{worker_budget}", *ninja_targets],
        cwd=src_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    ninja_seconds = time.perf_counter() - ninja_start
    if ninja_res.returncode != 0:
        raise RuntimeError(
            f"ninja failed ({mode}): {ninja_res.stdout[-1200:]}{ninja_res.stderr[-1200:]}"
        )

    meta_count, meta_seconds = _apply_legacy_meta(out_dir)
    wall_seconds = time.perf_counter() - wall_start
    cpu1 = _measure_child_cpu()

    ninja_log_path = src_dir / ".ninja_log"
    op_timings = (
        parse_ninja_log(
            ninja_log_path.read_text(encoding="utf-8"), graph.target_to_rule
        )
        if ninja_log_path.is_file()
        else {}
    )
    counts, files = _collect_output_inventory(
        out_dir, ("variable", "ttf", "otf", "webfonts")
    )
    measurement = RunMeasurement(
        mode=mode,
        source_origin=source_origin,
        git_sha=git_sha,
        worker_budget=worker_budget,
        wall_seconds=round(wall_seconds, 3),
        child_user_seconds=round(cpu1[0] - cpu0[0], 3) if cpu0 and cpu1 else None,
        child_system_seconds=round(cpu1[1] - cpu0[1], 3) if cpu0 and cpu1 else None,
        output_counts=counts,
        output_files=files,
        graph_edges=graph.total_edges,
        rule_counts=graph.rule_counts,
        operation_timings_ms={k: asdict(v) for k, v in op_timings.items()},
        phase_timings_seconds={
            "graph_generation": round(gen_seconds, 3),
            "ninja_execution": round(ninja_seconds, 3),
            "meta_postprocess": round(meta_seconds, 3),
        },
        notes=[f"meta_updated={meta_count}"],
    )
    return measurement, out_dir


def _parse_cache_events(log_text: str) -> dict[str, Any]:
    hits = sorted(set(re.findall(r"Cache hit: stage=([a-z0-9_-]+)", log_text)))
    misses = sorted(set(re.findall(r"Cache miss: stage=([a-z0-9_-]+)", log_text)))
    return {"stage_hits": hits, "stage_misses": misses}


def _run_maple_build(
    code_root: Path,
    work_dir: Path,
    *,
    mode: str,
    source_origin: str,
    git_sha: str,
    worker_budget: int,
    extra_args: list[str],
    extra_env: dict[str, str] | None = None,
    clean: bool = True,
) -> tuple[RunMeasurement, Path]:
    if clean:
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    for rel in ("sources", "pyproject.toml"):
        link_path = work_dir / rel
        if not link_path.exists() and (code_root / rel).exists():
            link_path.symlink_to(code_root / rel)
    cfg_path = work_dir / "config.json"
    if not cfg_path.exists():
        cfg_data = json.loads((code_root / "config.json").read_text(encoding="utf-8"))
        cfg_data["pool_size"] = worker_budget
        cfg_path.write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")

    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), env.get("PATH", "")]
    )
    env["PYTHONPATH"] = os.pathsep.join([str(code_root), env.get("PYTHONPATH", "")])
    if extra_env:
        env.update(extra_env)

    cmd = [sys.executable, str(code_root / "build.py"), *extra_args]
    cpu0 = _measure_child_cpu()
    wall_start = time.perf_counter()
    res = subprocess.run(
        cmd,
        cwd=work_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    wall_seconds = time.perf_counter() - wall_start
    cpu1 = _measure_child_cpu()
    if res.returncode != 0:
        raise RuntimeError(
            f"build.py failed ({mode}): {res.stdout[-1200:]}{res.stderr[-1200:]}"
        )

    out_dir = work_dir / "fonts"
    counts, files = _collect_output_inventory(
        out_dir, ("Variable", "TTF", "OTF", "TTF-AutoHint", "WOFF2")
    )
    combined_log = f"{res.stdout}\n{res.stderr}"
    cache_summary = _parse_cache_events(combined_log)
    cache_file = out_dir / "build-cache.json"
    if cache_file.is_file():
        cache_data = json.loads(cache_file.read_text(encoding="utf-8"))
        cache_summary["cache_schema"] = cache_data.get("version") or cache_data.get(
            "schema"
        )
        cache_summary["recorded_stages"] = sorted(cache_data.get("stages", {}).keys())
        base_id = cache_data.get("build_identity", {})
        if isinstance(base_id, dict) and "compiler_route" in base_id:
            cache_summary["compiler_route"] = base_id["compiler_route"]

    notes = [f"command={' '.join(extra_args)}"]
    if extra_env:
        notes.append(
            "env=" + ",".join(f"{k}={v}" for k, v in sorted(extra_env.items()))
        )
    return (
        RunMeasurement(
            mode=mode,
            source_origin=source_origin,
            git_sha=git_sha,
            worker_budget=worker_budget,
            wall_seconds=round(wall_seconds, 3),
            child_user_seconds=round(cpu1[0] - cpu0[0], 3) if cpu0 and cpu1 else None,
            child_system_seconds=round(cpu1[1] - cpu0[1], 3) if cpu0 and cpu1 else None,
            output_counts=counts,
            output_files=files,
            cache_summary=cache_summary,
            notes=notes,
        ),
        out_dir,
    )


def _shape_sample(
    font_path: Path, text: str = SHAPING_SAMPLE
) -> list[tuple[int, int, int, int]]:
    blob = hb.Blob.from_file_path(str(font_path))
    face = hb.Face(blob)
    hb_font = hb.Font(face)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf)
    return [
        (info.codepoint, pos.x_advance, pos.x_offset, pos.y_offset)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def _extract_stat_summary(font: TTFont) -> dict[str, Any] | None:
    if "STAT" not in font:
        return None
    stat = font["STAT"].table
    axes = [
        {
            "tag": axis.AxisTag,
            "ordering": axis.AxisOrdering,
            "name": font["name"].getDebugName(axis.AxisNameID),
        }
        for axis in (stat.DesignAxisRecord.Axis if stat.DesignAxisRecord else [])
    ]
    values = (
        [
            {
                "format": val.Format,
                "axisIndex": val.AxisIndex,
                "flags": val.Flags,
                "name": font["name"].getDebugName(val.ValueNameID),
                "value": getattr(val, "Value", None),
                "linkedValue": getattr(val, "LinkedValue", None),
            }
            for val in stat.AxisValueArray.AxisValue
        ]
        if stat.AxisValueArray
        else []
    )
    return {"axes": axes, "values": values}


def _extract_glyph_geometry(
    font: TTFont,
) -> dict[str, tuple[tuple[float, float, float, float] | None, float, float, int]]:
    """Return per-glyph (bbox, abs_area, signed_area, contour_count) from outlines."""
    glyph_set = font.getGlyphSet()
    geometry: dict[
        str, tuple[tuple[float, float, float, float] | None, float, float, int]
    ] = {}
    for gname in font.getGlyphOrder():
        glyph = glyph_set[gname]
        bpen = BoundsPen(glyph_set)
        apen = AreaPen(glyph_set)
        rpen = RecordingPen()
        glyph.draw(bpen)
        glyph.draw(apen)
        glyph.draw(rpen)
        bbox = (
            (
                round(float(bpen.bounds[0]), 2),
                round(float(bpen.bounds[1]), 2),
                round(float(bpen.bounds[2]), 2),
                round(float(bpen.bounds[3]), 2),
            )
            if bpen.bounds is not None
            else None
        )
        signed_area = round(float(apen.value), 2)
        abs_area = round(abs(signed_area), 2)
        contours = sum(1 for op, _ in rpen.value if op == "moveTo")
        geometry[gname] = (bbox, abs_area, signed_area, contours)
    return geometry


def _extract_hint_payloads(font: TTFont) -> dict[str, dict[str, Any]]:
    payloads: dict[str, dict[str, Any]] = {}
    for tag in HINT_TABLES:
        if tag in font:
            raw = font.getTableData(tag)
            payloads[tag] = {"bytes": len(raw), "sha256": _sha256_bytes(raw)}
    if "gasp" in font:
        payloads["gasp_range"] = {"range": dict(font["gasp"].gaspRange)}
    if "CFF " in font:
        top_dict = font["CFF "].cff.topDictIndex[0]
        private = getattr(top_dict, "Private", None)
        payloads["cff_subrs"] = {
            "global_subrs": len(font["CFF "].cff.GlobalSubrs),
            "local_subrs": len(private.Subrs)
            if private is not None and hasattr(private, "Subrs")
            else 0,
        }
    return payloads


def _extract_gvar_summary(font: TTFont) -> dict[str, Any] | None:
    if "gvar" not in font:
        return None
    gvar = font["gvar"]
    non_empty = sorted(
        (gname, len(variations))
        for gname, variations in gvar.variations.items()
        if variations
    )
    digest = _sha256_bytes(json.dumps(non_empty).encode("utf-8"))
    return {"varied_glyphs": len(non_empty), "tuple_count_sha256": digest}


def inspect_font_semantics(font_path: Path) -> dict[str, Any]:
    font = load_font(font_path)
    try:
        glyph_order = font.getGlyphOrder()
        best_cmap = font.getBestCmap() or {}
        cmap_items = sorted((int(cp), str(gn)) for cp, gn in best_cmap.items())
        hmtx = {
            name: (int(width), int(lsb))
            for name, (width, lsb) in font["hmtx"].metrics.items()
        }
        names = {
            name_id: font["name"].getDebugName(name_id)
            for name_id in KEY_NAME_IDS
            if font["name"].getDebugName(name_id) is not None
        }
        os2 = font.table("OS/2")
        head = font.table("head")
        hhea = font.table("hhea")
        post = font.table("post")
        meta = dict(cast("MetaTable", font["meta"]).data) if "meta" in font else None
        fvar = (
            {
                "axes": [
                    (a.axisTag, a.minValue, a.defaultValue, a.maxValue)
                    for a in font["fvar"].axes
                ],
                "instances": [
                    (
                        font["name"].getDebugName(inst.subfamilyNameID),
                        dict(inst.coordinates),
                    )
                    for inst in font["fvar"].instances
                ],
            }
            if "fvar" in font
            else None
        )
        avar = (
            {
                tag: sorted((float(k), float(v)) for k, v in seg.items())
                for tag, seg in sorted(font["avar"].segments.items())
            }
            if "avar" in font
            else None
        )
        return {
            "path": font_path.name,
            "size_bytes": font_path.stat().st_size,
            "sfnt_version": font.sfntVersion,
            "glyph_count": len(glyph_order),
            "glyph_order": glyph_order,
            "cmap": cmap_items,
            "cmap_sha256": _sha256_bytes(json.dumps(cmap_items).encode("utf-8")),
            "hmtx": hmtx,
            "widths_summary": sorted({w for w, _ in hmtx.values()}),
            "geometry": _extract_glyph_geometry(font),
            "names": names,
            "os2": {
                "usWeightClass": os2.usWeightClass,
                "fsSelection": os2.fsSelection,
                "fsType": os2.fsType,
                "xAvgCharWidth": os2.xAvgCharWidth,
                "panose": (os2.panose.bFamilyType, os2.panose.bProportion),
                "sTypoAscender": os2.sTypoAscender,
                "sTypoDescender": os2.sTypoDescender,
                "usWinAscent": os2.usWinAscent,
                "usWinDescent": os2.usWinDescent,
            },
            "head": {
                "fontRevision": round(float(head.fontRevision), 3),
                "macStyle": head.macStyle,
                "unitsPerEm": head.unitsPerEm,
                "flags": head.flags,
            },
            "hhea": {
                "ascent": hhea.ascent,
                "descent": hhea.descent,
                "advanceWidthMax": hhea.advanceWidthMax,
                "caretSlopeRise": hhea.caretSlopeRise,
                "caretSlopeRun": hhea.caretSlopeRun,
            },
            "post": {
                "isFixedPitch": bool(post.isFixedPitch),
                "italicAngle": round(float(post.italicAngle), 3),
            },
            "stat": _extract_stat_summary(font),
            "fvar": fvar,
            "avar": avar,
            "gvar": _extract_gvar_summary(font),
            "meta": meta,
            "hint_payloads": _extract_hint_payloads(font),
            "shaping_sample": _shape_sample(font_path),
        }
    finally:
        font.close()


def compare_font_pair(ref_path: Path, cand_path: Path) -> dict[str, Any]:
    ref = inspect_font_semantics(ref_path)
    cand = inspect_font_semantics(cand_path)
    diffs: dict[str, Any] = {}
    nonsemantic_diffs: dict[str, Any] = {}

    for key in (
        "sfnt_version",
        "glyph_count",
        "widths_summary",
        "os2",
        "hhea",
        "post",
        "stat",
        "fvar",
        "avar",
        "gvar",
        "meta",
        "hint_payloads",
        "shaping_sample",
    ):
        if ref[key] != cand[key]:
            diffs[key] = {"ref": ref[key], "cand": cand[key]}

    # Separate narrow version-only diffs in head/name from semantic diffs
    if ref["head"] != cand["head"]:
        ref_h = dict(ref["head"])
        cand_h = dict(cand["head"])
        rev_diff = ref_h.pop("fontRevision") != cand_h.pop("fontRevision")
        if ref_h != cand_h:
            diffs["head"] = {"ref": ref["head"], "cand": cand["head"]}
        elif rev_diff:
            nonsemantic_diffs["head.fontRevision"] = {
                "ref": ref["head"]["fontRevision"],
                "cand": cand["head"]["fontRevision"],
            }

    if ref["names"] != cand["names"]:
        ref_n = dict(ref["names"])
        cand_n = dict(cand["names"])
        v_ref = ref_n.pop(5, None)
        v_cand = cand_n.pop(5, None)
        if ref_n != cand_n:
            diffs["names"] = {"ref": ref["names"], "cand": cand["names"]}
        elif v_ref != v_cand:
            nonsemantic_diffs["name.5"] = {"ref": v_ref, "cand": v_cand}

    # cmap diff
    if ref["cmap_sha256"] != cand["cmap_sha256"]:
        ref_cm = dict(ref["cmap"])
        cand_cm = dict(cand["cmap"])
        all_cps = sorted(set(ref_cm) | set(cand_cm))
        cm_diffs = [
            (cp, ref_cm.get(cp), cand_cm.get(cp))
            for cp in all_cps
            if ref_cm.get(cp) != cand_cm.get(cp)
        ]
        diffs["cmap"] = {"diff_count": len(cm_diffs), "sample": cm_diffs[:8]}

    # glyph names
    if ref["glyph_order"] != cand["glyph_order"]:
        ref_set = set(ref["glyph_order"])
        cand_set = set(cand["glyph_order"])
        diffs["glyph_names"] = {
            "ref_only_count": len(ref_set - cand_set),
            "cand_only_count": len(cand_set - ref_set),
            "sample_ref_only": sorted(ref_set - cand_set)[:8],
            "sample_cand_only": sorted(cand_set - ref_set)[:8],
        }

    # hmtx widths & LSBs on shared glyphs
    shared_glyphs = sorted(set(ref["hmtx"]) & set(cand["hmtx"]))
    hmtx_diffs = [
        {"glyph": g, "ref": ref["hmtx"][g], "cand": cand["hmtx"][g]}
        for g in shared_glyphs
        if ref["hmtx"][g] != cand["hmtx"][g]
    ]
    if hmtx_diffs:
        diffs["hmtx_width_lsb"] = {
            "diff_count": len(hmtx_diffs),
            "sample": hmtx_diffs[:8],
        }

    # Contours / geometry (bbox, filled abs_area, contour_count) vs winding-only flips
    geom_diffs: list[dict[str, Any]] = []
    winding_only_diffs: list[str] = []
    for g in shared_glyphs:
        r_bbox, r_abs, r_signed, r_cnt = ref["geometry"][g]
        c_bbox, c_abs, c_signed, c_cnt = cand["geometry"][g]
        if (r_bbox, r_abs, r_cnt) != (c_bbox, c_abs, c_cnt):
            geom_diffs.append(
                {
                    "glyph": g,
                    "ref": {
                        "bbox": r_bbox,
                        "abs_area": r_abs,
                        "contours": r_cnt,
                    },
                    "cand": {
                        "bbox": c_bbox,
                        "abs_area": c_abs,
                        "contours": c_cnt,
                    },
                }
            )
        elif r_signed != c_signed:
            winding_only_diffs.append(g)
    if geom_diffs:
        diffs["geometry"] = {
            "diff_count": len(geom_diffs),
            "sample": geom_diffs[:8],
        }
    if winding_only_diffs:
        diffs["contour_winding"] = {
            "flipped_count": len(winding_only_diffs),
            "sample": winding_only_diffs[:8],
        }

    return {
        "file": ref_path.name,
        "ref_size": ref["size_bytes"],
        "cand_size": cand["size_bytes"],
        "identical_semantics": not diffs,
        "diffs": diffs,
        "nonsemantic_diffs": nonsemantic_diffs,
    }


def compare_artifact_dirs(
    ref_root: Path,
    cand_root: Path,
    dir_mapping: tuple[tuple[str, str], ...],
) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    validation_errors: list[str] = []
    for ref_sub, cand_sub in dir_mapping:
        ref_dir = ref_root / ref_sub
        cand_dir = cand_root / cand_sub
        if not ref_dir.is_dir():
            validation_errors.append(f"Missing reference format dir: {ref_sub}")
            groups[ref_sub] = []
            continue
        if not cand_dir.is_dir():
            validation_errors.append(f"Missing candidate format dir: {cand_sub}")
            groups[ref_sub] = []
            continue
        ref_files = {p.name: p for p in sorted(ref_dir.iterdir()) if p.is_file()}
        cand_files = {p.name: p for p in sorted(cand_dir.iterdir()) if p.is_file()}
        if not ref_files:
            validation_errors.append(f"Empty reference format dir: {ref_sub}")
        if not cand_files:
            validation_errors.append(f"Empty candidate format dir: {cand_sub}")
        missing = sorted(set(ref_files) - set(cand_files))
        extra = sorted(set(cand_files) - set(ref_files))
        if missing:
            validation_errors.append(f"{ref_sub}: missing in candidate: {missing}")
        if extra:
            validation_errors.append(f"{ref_sub}: extra in candidate: {extra}")
        group = [
            compare_font_pair(ref_files[name], cand_files[name])
            for name in sorted(set(ref_files) & set(cand_files))
        ]
        groups[ref_sub] = group
    return {
        "artifact_set_valid": not validation_errors,
        "validation_errors": validation_errors,
        "formats": groups,
    }


def _add_temp_worktree(repo_root: Path, git_ref: str, dest: Path) -> str:
    sha = _git_output(repo_root, "rev-parse", git_ref)
    res = subprocess.run(
        ["git", "worktree", "add", "--detach", str(dest), sha],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"git worktree add {git_ref} failed: {res.stderr}")
    return sha


def _remove_temp_worktree(repo_root: Path, dest: Path) -> None:
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(dest)],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible gftools vs Maple pipeline comparison & instrumentation."
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=os.cpu_count() or 2,
        help="Pinned worker budget for Ninja and Maple pool_size.",
    )
    parser.add_argument(
        "--styles",
        type=str,
        default=None,
        help="Optional comma-separated static style filter (e.g. Regular,Bold,Italic,BoldItalic).",
    )
    parser.add_argument(
        "--modes",
        type=str,
        default="legacy-variable,pre-provider-887,matched-source-equal,candidate,warm-partial",
        help=(
            "Comma-separated modes: legacy-variable, legacy-variable-full, "
            "pre-provider-887, matched-source-equal, candidate, "
            "candidate-provider, candidate-fallback, warm-partial"
        ),
    )
    parser.add_argument(
        "--legacy-ref",
        type=str,
        default=DEFAULT_LEGACY_REF,
        help="Immutable git ref for legacy variable baseline.",
    )
    parser.add_argument(
        "--pre-provider-ref",
        type=str,
        default=DEFAULT_PRE_PROVIDER_REF,
        help="Immutable git ref for pre-provider #887 baseline.",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write full JSON measurement report.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    head_sha = _git_output(repo_root, "rev-parse", "HEAD")
    styles = (
        [item.strip() for item in args.styles.split(",") if item.strip()]
        if args.styles
        else None
    )
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]

    report: dict[str, Any] = {
        "environment": collect_environment_info(repo_root, args.workers),
        "styles_filter": styles,
        "runs": {},
        "comparisons": {},
    }

    worktrees: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="maple-compare-") as tmp:
        tmp_root = Path(tmp)
        out_dirs: dict[str, Path] = {}
        try:
            if "legacy-variable" in modes or "legacy-variable-full" in modes:
                wt_legacy = tmp_root / "wt-legacy-variable"
                legacy_sha = _add_temp_worktree(repo_root, args.legacy_ref, wt_legacy)
                worktrees.append(wt_legacy)
                report["environment"]["legacy_variable_sources_sha256"] = (
                    fingerprint_sources(wt_legacy / "sources")
                )
                if "legacy-variable-full" in modes:
                    m, d = _run_gftools_from_sources(
                        repo_root,
                        wt_legacy / "sources",
                        tmp_root / "run-legacy-variable-full",
                        mode="legacy-variable-full",
                        source_origin="immutable-legacy-variable",
                        git_sha=legacy_sha,
                        worker_budget=args.workers,
                        build_webfont=True,
                        autohint_ttf=True,
                        styles=styles,
                    )
                    report["runs"]["legacy-variable-full"] = asdict(m)
                    out_dirs["legacy-variable-full"] = d
                if "legacy-variable" in modes:
                    m, d = _run_gftools_from_sources(
                        repo_root,
                        wt_legacy / "sources",
                        tmp_root / "run-legacy-variable",
                        mode="legacy-variable",
                        source_origin="immutable-legacy-variable",
                        git_sha=legacy_sha,
                        worker_budget=args.workers,
                        build_webfont=False,
                        autohint_ttf=False,
                        styles=styles,
                    )
                    report["runs"]["legacy-variable"] = asdict(m)
                    out_dirs["legacy-variable"] = d

            if "pre-provider-887" in modes:
                wt_pre = tmp_root / "wt-pre-provider-887"
                pre_sha = _add_temp_worktree(repo_root, args.pre_provider_ref, wt_pre)
                worktrees.append(wt_pre)
                extra = ["--googlefonts", "--no-cache"]
                if styles == ["Regular", "Bold", "Italic", "BoldItalic"]:
                    extra.append("--least-styles")
                m, d = _run_maple_build(
                    wt_pre,
                    tmp_root / "run-pre-provider-887",
                    mode="pre-provider-887",
                    source_origin="immutable-pre-provider-887",
                    git_sha=pre_sha,
                    worker_budget=args.workers,
                    extra_args=extra,
                )
                report["runs"]["pre-provider-887"] = asdict(m)
                out_dirs["pre-provider-887"] = d

            if "matched-source-equal" in modes:
                m, d = _run_gftools_from_sources(
                    repo_root,
                    repo_root / "sources",
                    tmp_root / "run-matched-source-equal",
                    mode="matched-source-equal",
                    source_origin="current-worktree-matched-source",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    build_webfont=False,
                    autohint_ttf=False,
                    styles=styles,
                )
                report["runs"]["matched-source-equal"] = asdict(m)
                out_dirs["matched-source-equal"] = d

            for mode_name, env_override in (
                ("candidate", None),
                ("candidate-provider", {"MAPLE_GFTOOLS_PROVIDER": "official"}),
                ("candidate-fallback", {"MAPLE_GFTOOLS_PROVIDER": "fallback"}),
            ):
                if mode_name not in modes:
                    continue
                extra = ["--googlefonts", "--no-cache"]
                if styles == ["Regular", "Bold", "Italic", "BoldItalic"]:
                    extra.append("--least-styles")
                m, d = _run_maple_build(
                    repo_root,
                    tmp_root / f"run-{mode_name}",
                    mode=mode_name,
                    source_origin="current-worktree",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    extra_args=extra,
                    extra_env=env_override,
                )
                report["runs"][mode_name] = asdict(m)
                out_dirs[mode_name] = d

            if "warm-partial" in modes and "candidate" in out_dirs:
                warm_args = ["--googlefonts", "--cache"]
                if styles == ["Regular", "Bold", "Italic", "BoldItalic"]:
                    warm_args.append("--least-styles")
                m_warm, _ = _run_maple_build(
                    repo_root,
                    tmp_root / "run-candidate",
                    mode="candidate-warm",
                    source_origin="current-worktree",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    extra_args=warm_args,
                    clean=False,
                )
                report["runs"]["candidate-warm"] = asdict(m_warm)

                shutil.rmtree(out_dirs["candidate"] / "OTF", ignore_errors=True)
                m_partial, _ = _run_maple_build(
                    repo_root,
                    tmp_root / "run-candidate",
                    mode="candidate-partial-otf",
                    source_origin="current-worktree",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    extra_args=warm_args,
                    clean=False,
                )
                report["runs"]["candidate-partial-otf"] = asdict(m_partial)

            pairs: list[tuple[str, str, str, tuple[tuple[str, str], ...]]] = [
                (
                    "pre_provider_887_vs_candidate",
                    "pre-provider-887",
                    "candidate",
                    (("Variable", "Variable"), ("TTF", "TTF"), ("OTF", "OTF")),
                ),
                (
                    "pre_provider_887_vs_candidate_provider",
                    "pre-provider-887",
                    "candidate-provider",
                    (("Variable", "Variable"), ("TTF", "TTF"), ("OTF", "OTF")),
                ),
                (
                    "legacy_variable_vs_candidate",
                    "legacy-variable",
                    "candidate",
                    (("variable", "Variable"), ("ttf", "TTF"), ("otf", "OTF")),
                ),
                (
                    "matched_source_equal_vs_candidate_provider",
                    "matched-source-equal",
                    "candidate-provider",
                    (("variable", "Variable"), ("ttf", "TTF"), ("otf", "OTF")),
                ),
                (
                    "candidate_fallback_vs_candidate_provider",
                    "candidate-fallback",
                    "candidate-provider",
                    (("Variable", "Variable"), ("TTF", "TTF"), ("OTF", "OTF")),
                ),
            ]
            for label, ref_key, cand_key, mapping in pairs:
                if ref_key in out_dirs and cand_key in out_dirs:
                    report["comparisons"][label] = compare_artifact_dirs(
                        out_dirs[ref_key], out_dirs[cand_key], mapping
                    )
        finally:
            for wt in worktrees:
                _remove_temp_worktree(repo_root, wt)

    serialized = json.dumps(report, indent=2, sort_keys=False)
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(serialized, encoding="utf-8")
    sys.stdout.write(serialized + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
