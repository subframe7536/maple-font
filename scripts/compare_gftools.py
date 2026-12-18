#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, cast

import uharfbuzz as hb
import yaml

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
SHAPING_SAMPLE = "-> => != === <= >= Hello 0123"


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
    worker_budget: int
    wall_seconds: float
    child_user_seconds: float
    child_system_seconds: float
    child_max_rss_kb: int
    output_counts: dict[str, int] = field(default_factory=dict)
    graph_edges: int = 0
    rule_counts: dict[str, int] = field(default_factory=dict)
    operation_timings_ms: dict[str, dict[str, int]] = field(default_factory=dict)
    phase_timings_seconds: dict[str, float] = field(default_factory=dict)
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


def collect_environment_info(repo_root: Path, worker_budget: int) -> dict[str, Any]:
    versions = {pkg: _package_version(pkg) for pkg in PINNED_PACKAGES}

    source_dir = repo_root / "sources"
    source_pins: dict[str, str] = {}
    for rel in (
        "config.yaml",
        "MapleMono.designspace",
        "MapleMono-Italic.designspace",
    ):
        path = source_dir / rel
        if path.is_file():
            source_pins[rel] = _sha256_file(path)
    for ufo_dir in sorted(source_dir.glob("*.ufo")):
        if ufo_dir.is_dir():
            source_pins[ufo_dir.name] = _sha256_tree(ufo_dir)

    return {
        "head_sha": _git_output(repo_root, "rev-parse", "HEAD"),
        "variable_sha": _git_output(repo_root, "rev-parse", "origin/variable"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "worker_budget": worker_budget,
        "packages": versions,
        "sources_sha256": source_pins,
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
            match = re.match(r"^build\s+(.+?):\s+(\S+)", line)
            if not match:
                current_build_rule = None
                continue
            outputs_part, rule_name = match.group(1), match.group(2)
            rule_counts[rule_name] += 1
            current_build_rule = rule_name
            for target in outputs_part.split():
                if target == "|":
                    break
                target_to_rule[target.replace("$:", ":")] = rule_name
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


def _measure_child_usage() -> tuple[float, float, int]:
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime, usage.ru_stime, usage.ru_maxrss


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


def _run_legacy_gftools(
    repo_root: Path,
    work_dir: Path,
    *,
    mode: str,
    worker_budget: int,
    build_webfont: bool,
    autohint_ttf: bool,
    extra_config: dict[str, Any] | None = None,
    styles: list[str] | None = None,
) -> tuple[RunMeasurement, Path]:
    shutil.rmtree(work_dir, ignore_errors=True)
    src_dir = work_dir / "sources"
    out_dir = work_dir / "fonts"
    shutil.copytree(repo_root / "sources", src_dir, symlinks=True)

    config = yaml.safe_load((src_dir / "config.yaml").read_text(encoding="utf-8"))
    config["outputDir"] = str(out_dir)
    config["buildWebfont"] = build_webfont
    config["autohintTTF"] = autohint_ttf
    if extra_config:
        config.update(extra_config)
    (src_dir / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
    )

    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), env.get("PATH", "")]
    )
    env["PYTHONPATH"] = os.pathsep.join([str(repo_root), env.get("PYTHONPATH", "")])

    u0, s0, _ = _measure_child_usage()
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
        for target in graph.target_to_rule:
            name = Path(target).name
            if target.endswith(".buildStatstamp") or (
                name.endswith((".ttf", ".otf", ".woff2"))
                and (
                    "[wght]" in name
                    or any(
                        name.endswith(f"-{style}{Path(name).suffix}")
                        for style in style_set
                    )
                )
            ):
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
    u1, s1, max_rss = _measure_child_usage()

    ninja_log_path = src_dir / ".ninja_log"
    op_timings = (
        parse_ninja_log(
            ninja_log_path.read_text(encoding="utf-8"), graph.target_to_rule
        )
        if ninja_log_path.is_file()
        else {}
    )

    counts = {
        sub: len(list((out_dir / sub).glob("*")))
        for sub in ("variable", "ttf", "otf", "webfonts")
        if (out_dir / sub).is_dir()
    }
    measurement = RunMeasurement(
        mode=mode,
        worker_budget=worker_budget,
        wall_seconds=round(wall_seconds, 3),
        child_user_seconds=round(u1 - u0, 3),
        child_system_seconds=round(s1 - s0, 3),
        child_max_rss_kb=max_rss,
        output_counts=counts,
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


def _run_maple_build(
    repo_root: Path,
    work_dir: Path,
    *,
    mode: str,
    worker_budget: int,
    extra_args: list[str],
    clean: bool = True,
) -> tuple[RunMeasurement, Path]:
    if clean:
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    for rel in ("sources", "pyproject.toml"):
        link_path = work_dir / rel
        if not link_path.exists() and (repo_root / rel).exists():
            link_path.symlink_to(repo_root / rel)
    cfg_path = work_dir / "config.json"
    if not cfg_path.exists():
        cfg_data = json.loads((repo_root / "config.json").read_text(encoding="utf-8"))
        cfg_data["pool_size"] = worker_budget
        cfg_path.write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")

    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(
        [str(Path(sys.executable).parent), env.get("PATH", "")]
    )
    env["PYTHONPATH"] = os.pathsep.join([str(repo_root), env.get("PYTHONPATH", "")])

    cmd = [
        sys.executable,
        str(repo_root / "build.py"),
        *extra_args,
    ]
    u0, s0, _ = _measure_child_usage()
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
    u1, s1, max_rss = _measure_child_usage()
    if res.returncode != 0:
        raise RuntimeError(
            f"build.py failed ({mode}): {res.stdout[-1200:]}{res.stderr[-1200:]}"
        )

    out_dir = work_dir / "fonts"
    counts = {
        sub: len(list((out_dir / sub).glob("*")))
        for sub in ("Variable", "TTF", "OTF", "TTF-AutoHint", "WOFF2")
        if (out_dir / sub).is_dir()
    }
    return (
        RunMeasurement(
            mode=mode,
            worker_budget=worker_budget,
            wall_seconds=round(wall_seconds, 3),
            child_user_seconds=round(u1 - u0, 3),
            child_system_seconds=round(s1 - s0, 3),
            child_max_rss_kb=max_rss,
            output_counts=counts,
            notes=[f"command={' '.join(extra_args)}"],
        ),
        out_dir,
    )


def _shape_sample(
    font_path: Path, text: str = SHAPING_SAMPLE
) -> list[tuple[int, int, int]]:
    blob = hb.Blob.from_file_path(str(font_path))
    face = hb.Face(blob)
    hb_font = hb.Font(face)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf)
    return [
        (info.codepoint, pos.x_advance, pos.x_offset)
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


def inspect_font_semantics(font_path: Path) -> dict[str, Any]:
    font = load_font(font_path)
    try:
        glyph_order = font.getGlyphOrder()
        hmtx = {name: width for name, (width, _) in font["hmtx"].metrics.items()}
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
        hint_tables = sorted(t for t in ("gasp", "prep", "fpgm", "cvt ") if t in font)
        gasp = dict(font["gasp"].gaspRange) if "gasp" in font else None
        return {
            "path": font_path.name,
            "size_bytes": font_path.stat().st_size,
            "sfnt_version": font.sfntVersion,
            "glyph_count": len(glyph_order),
            "glyph_order": glyph_order,
            "widths_summary": sorted(set(hmtx.values())),
            "hmtx": hmtx,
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
            "meta": meta,
            "hint_tables": hint_tables,
            "gasp": gasp,
            "shaping_sample": _shape_sample(font_path),
        }
    finally:
        font.close()


def compare_font_pair(ref_path: Path, cand_path: Path) -> dict[str, Any]:
    ref = inspect_font_semantics(ref_path)
    cand = inspect_font_semantics(cand_path)
    diffs: dict[str, Any] = {}
    for key in (
        "sfnt_version",
        "glyph_count",
        "widths_summary",
        "names",
        "os2",
        "head",
        "hhea",
        "post",
        "stat",
        "fvar",
        "meta",
        "hint_tables",
        "gasp",
        "shaping_sample",
    ):
        if ref[key] != cand[key]:
            diffs[key] = {"ref": ref[key], "cand": cand[key]}

    if ref["glyph_order"] != cand["glyph_order"]:
        ref_set = set(ref["glyph_order"])
        cand_set = set(cand["glyph_order"])
        diffs["glyph_names"] = {
            "ref_only_count": len(ref_set - cand_set),
            "cand_only_count": len(cand_set - ref_set),
            "sample_ref_only": sorted(ref_set - cand_set)[:8],
            "sample_cand_only": sorted(cand_set - ref_set)[:8],
        }

    return {
        "file": ref_path.name,
        "ref_size": ref["size_bytes"],
        "cand_size": cand["size_bytes"],
        "identical_semantics": not diffs,
        "diffs": diffs,
    }


def compare_artifact_dirs(
    ref_root: Path,
    cand_root: Path,
    dir_mapping: tuple[tuple[str, str], ...],
) -> dict[str, list[dict[str, Any]]]:
    results: dict[str, list[dict[str, Any]]] = {}
    for ref_sub, cand_sub in dir_mapping:
        ref_dir = ref_root / ref_sub
        cand_dir = cand_root / cand_sub
        group: list[dict[str, Any]] = []
        if ref_dir.is_dir() and cand_dir.is_dir():
            for ref_file in sorted(ref_dir.iterdir()):
                if not ref_file.is_file():
                    continue
                cand_file = cand_dir / ref_file.name
                if cand_file.is_file():
                    group.append(compare_font_pair(ref_file, cand_file))
                else:
                    group.append({"file": ref_file.name, "missing_in_cand": True})
        results[ref_sub] = group
    return results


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
        help="Optional comma-separated static style filter (e.g. Regular,Italic) for faster checks.",
    )
    parser.add_argument(
        "--modes",
        type=str,
        default="legacy-full,legacy-equal,candidate",
        help="Comma-separated modes: legacy-full, legacy-equal, candidate, warm-partial",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write full JSON measurement report.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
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

    with tempfile.TemporaryDirectory(prefix="maple-compare-") as tmp:
        tmp_root = Path(tmp)
        out_dirs: dict[str, Path] = {}

        if "legacy-full" in modes:
            m, d = _run_legacy_gftools(
                repo_root,
                tmp_root / "legacy-full",
                mode="legacy-full",
                worker_budget=args.workers,
                build_webfont=True,
                autohint_ttf=True,
                styles=styles,
            )
            report["runs"]["legacy-full"] = asdict(m)
            out_dirs["legacy-full"] = d

        if "legacy-equal" in modes:
            m, d = _run_legacy_gftools(
                repo_root,
                tmp_root / "legacy-equal",
                mode="legacy-equal",
                worker_budget=args.workers,
                build_webfont=False,
                autohint_ttf=False,
                styles=styles,
            )
            report["runs"]["legacy-equal"] = asdict(m)
            out_dirs["legacy-equal"] = d

        if "candidate" in modes:
            extra_args = ["--googlefonts", "--no-cache"]
            if styles == ["Regular", "Bold", "Italic", "BoldItalic"]:
                extra_args.append("--least-styles")
            m, d = _run_maple_build(
                repo_root,
                tmp_root / "candidate",
                mode="candidate",
                worker_budget=args.workers,
                extra_args=extra_args,
            )
            report["runs"]["candidate"] = asdict(m)
            out_dirs["candidate"] = d

        if "warm-partial" in modes and "candidate" in out_dirs:
            # Warm full hit
            warm_args = ["--googlefonts", "--cache"]
            if styles == ["Regular", "Bold", "Italic", "BoldItalic"]:
                warm_args.append("--least-styles")
            m_warm, _ = _run_maple_build(
                repo_root,
                tmp_root / "candidate",
                mode="candidate-warm",
                worker_budget=args.workers,
                extra_args=warm_args,
                clean=False,
            )
            report["runs"]["candidate-warm"] = asdict(m_warm)

            # Partial rebuild: remove OTF outputs so only OTF rebuilds while Variable+TTF hit cache
            shutil.rmtree(out_dirs["candidate"] / "OTF", ignore_errors=True)
            m_partial, _ = _run_maple_build(
                repo_root,
                tmp_root / "candidate",
                mode="candidate-partial-otf",
                worker_budget=args.workers,
                extra_args=warm_args,
                clean=False,
            )
            report["runs"]["candidate-partial-otf"] = asdict(m_partial)

        if "legacy-equal" in out_dirs and "candidate" in out_dirs:
            report["comparisons"]["legacy_equal_vs_candidate"] = compare_artifact_dirs(
                out_dirs["legacy-equal"],
                out_dirs["candidate"],
                (("variable", "Variable"), ("ttf", "TTF"), ("otf", "OTF")),
            )

        if "legacy-full" in out_dirs and "legacy-equal" in out_dirs:
            report["comparisons"]["legacy_full_hinted_vs_unhinted_ttf"] = (
                compare_artifact_dirs(
                    out_dirs["legacy-full"],
                    out_dirs["legacy-equal"],
                    (("ttf", "ttf"),),
                )
            )

    serialized = json.dumps(report, indent=2, sort_keys=False)
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(serialized, encoding="utf-8")
    sys.stdout.write(serialized + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
