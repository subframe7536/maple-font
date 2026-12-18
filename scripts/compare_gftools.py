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
from typing import Any, Literal, cast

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
    "fontmake",
    "fonttools",
    "ufo2ft",
    "ninja",
    "ttfautohint-py",
    "fontbakery",
    "brotli",
    "uharfbuzz",
)

KEY_NAME_IDS: tuple[int, ...] = (1, 2, 4, 5, 6, 16, 17, 25)
HINT_TABLES: tuple[str, ...] = ("cvt ", "fpgm", "gasp", "prep")
DEFAULT_LEGACY_REF = "ca6ddbae9fddddb5ab906352ee35752ac8e9f420"
DEFAULT_PRE_PROVIDER_REF = "972fb52cac7266522d43af048957b08a6d20b70d"

ALL_STATIC_STYLES: tuple[str, ...] = (
    "Thin",
    "ExtraLight",
    "Light",
    "Regular",
    "Medium",
    "SemiBold",
    "Bold",
    "ExtraBold",
    "ThinItalic",
    "ExtraLightItalic",
    "LightItalic",
    "Italic",
    "MediumItalic",
    "SemiBoldItalic",
    "BoldItalic",
    "ExtraBoldItalic",
)
RIBBI_STYLES: tuple[str, ...] = ("Regular", "Bold", "Italic", "BoldItalic")
VALID_MODES: frozenset[str] = frozenset(
    {
        "legacy-variable",
        "legacy-variable-full",
        "pre-provider-887",
        "matched-source-equal",
        "candidate",
        "candidate-raw",
        "warm-partial",
    }
)
SHAPING_PROBES: tuple[tuple[str, str, dict[str, bool]], ...] = (
    (
        "default_calt",
        "-> => != === <= >= := ::= ==: :== ::: <==> <-> Hello 0123 Привет Ω",
        {},
    ),
    ("calt_off", "-> => != === := ::= ==: :==", {"calt": False}),
    ("ss01_on", "== === != !==", {"ss01": True}),
    ("cv01_on", "@ $ & % Q => ->", {"cv01": True}),
)


@dataclass(frozen=True)
class NinjaGraphSummary:
    total_edges: int
    rule_counts: dict[str, int]
    rules: dict[str, str]
    target_to_rule: dict[str, str]
    sample_args_by_rule: dict[str, str] = field(default_factory=dict)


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
    compiler_route: str | None = None
    sources_sha256: dict[str, str] = field(default_factory=dict)
    output_counts: dict[str, int] = field(default_factory=dict)
    output_files: dict[str, list[str]] = field(default_factory=dict)
    inventory_validation: dict[str, Any] = field(default_factory=dict)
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
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "worker_budget": worker_budget,
        "packages": {pkg: _package_version(pkg) for pkg in PINNED_PACKAGES},
        "worktree_sources_sha256": fingerprint_sources(repo_root / "sources"),
    }


def parse_and_validate_styles(raw_styles: str | None) -> tuple[tuple[str, ...], bool]:
    """Validate requested styles: either full 16 styles or exact RIBBI set (any order)."""
    if raw_styles is None:
        return ALL_STATIC_STYLES, False
    items = [item.strip() for item in raw_styles.split(",")]
    if not items or any(not item for item in items):
        raise ValueError(f"Invalid empty style entry in --styles={raw_styles!r}")
    if len(items) != len(set(items)):
        raise ValueError(f"Duplicate styles in --styles={raw_styles!r}")
    item_set = set(items)
    if item_set == set(RIBBI_STYLES):
        return RIBBI_STYLES, True
    if item_set == set(ALL_STATIC_STYLES):
        return ALL_STATIC_STYLES, False
    raise ValueError(
        f"Unsupported style set {items!r}; must be full 16 styles or exact RIBBI set {list(RIBBI_STYLES)}"
    )


def parse_and_validate_modes(raw_modes: str) -> list[str]:
    """Validate requested benchmark modes and their dependencies."""
    items = [item.strip() for item in raw_modes.split(",")]
    if not items or any(not item for item in items):
        raise ValueError(f"Invalid empty mode entry in --modes={raw_modes!r}")
    if len(items) != len(set(items)):
        raise ValueError(f"Duplicate modes in --modes={raw_modes!r}")
    unknown = sorted(set(items) - VALID_MODES)
    if unknown:
        raise ValueError(
            f"Unknown mode(s): {unknown}. Valid modes: {sorted(VALID_MODES)}"
        )
    if "warm-partial" in items and "candidate" not in items:
        raise ValueError("Mode 'warm-partial' requires 'candidate' to be included")
    return items


def expected_artifact_inventory(
    styles: tuple[str, ...],
    *,
    layout: Literal["maple", "gftools"],
    include_webfonts: bool = False,
) -> dict[str, list[str]]:
    vf_dir = "Variable" if layout == "maple" else "variable"
    ttf_dir = "TTF" if layout == "maple" else "ttf"
    otf_dir = "OTF" if layout == "maple" else "otf"
    inventory: dict[str, list[str]] = {
        vf_dir: ["MapleMono-Italic[wght].ttf", "MapleMono[wght].ttf"],
        ttf_dir: sorted(f"MapleMono-{style}.ttf" for style in styles),
        otf_dir: sorted(f"MapleMono-{style}.otf" for style in styles),
    }
    if include_webfonts:
        inventory["webfonts"] = sorted(
            [
                "MapleMono[wght].woff2",
                "MapleMono-Italic[wght].woff2",
                *(f"MapleMono-{style}.woff2" for style in styles),
            ]
        )
    return inventory


def validate_output_inventory(
    out_dir: Path,
    expected: dict[str, list[str]],
) -> dict[str, Any]:
    errors: list[str] = []
    actual_counts: dict[str, int] = {}
    expected_inventory = {sub: sorted(files) for sub, files in expected.items()}
    expected_counts = {sub: len(files) for sub, files in expected_inventory.items()}
    reported_extra_rel: set[str] = set()
    for sub, expected_files in expected_inventory.items():
        sub_dir = out_dir / sub
        if not sub_dir.is_dir():
            errors.append(f"Missing expected format directory: {sub}")
            actual_counts[sub] = 0
            continue
        actual_files = sorted(p.name for p in sub_dir.iterdir() if p.is_file())
        actual_counts[sub] = len(actual_files)
        missing = sorted(set(expected_files) - set(actual_files))
        extra = sorted(set(actual_files) - set(expected_files))
        if missing:
            errors.append(f"{sub}: missing expected files: {missing}")
        if extra:
            errors.append(f"{sub}: unexpected extra files: {extra}")
            reported_extra_rel.update(f"{sub}/{name}" for name in extra)

    if out_dir.is_dir():
        expected_rel_paths = {
            f"{sub}/{name}"
            for sub, files in expected_inventory.items()
            for name in files
        }
        unexpected_fonts: list[str] = []
        for dirpath, dirnames, filenames in os.walk(out_dir):
            dirnames[:] = sorted(d for d in dirnames if d not in {"temp", ".cjk-temp"})
            cur = Path(dirpath)
            for fname in sorted(filenames):
                if Path(fname).suffix.lower() not in {
                    ".ttf",
                    ".otf",
                    ".woff",
                    ".woff2",
                }:
                    continue
                rel = (cur / fname).relative_to(out_dir).as_posix()
                if rel not in expected_rel_paths and rel not in reported_extra_rel:
                    unexpected_fonts.append(rel)
        if unexpected_fonts:
            errors.append(f"Unexpected published font files: {unexpected_fonts}")

    return {
        "valid": not errors,
        "errors": errors,
        "expected_inventory": expected_inventory,
        "expected_counts": expected_counts,
        "actual_counts": actual_counts,
    }


def _join_ninja_continuations(text: str) -> list[str]:
    joined: list[str] = []
    buffer = ""
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r")
        if line.endswith("$"):
            buffer += line[:-1]
            continue
        if buffer:
            joined.append(buffer + line.lstrip())
            buffer = ""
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
            and line.strip().startswith("args = ")
            and current_build_rule not in sample_args_by_rule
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
    ninja_log_text: str,
    target_to_rule: dict[str, str],
) -> dict[str, OperationTiming]:
    durations: dict[str, list[int]] = defaultdict(list)
    for line in ninja_log_text.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        start_ms = int(parts[0])
        end_ms = int(parts[1])
        target = parts[3]
        rule = target_to_rule.get(target, "unknown")
        durations[rule].append(max(0, end_ms - start_ms))

    summary: dict[str, OperationTiming] = {}
    for rule, values in sorted(durations.items()):
        summary[rule] = OperationTiming(
            count=len(values),
            total_ms=sum(values),
            min_ms=min(values),
            max_ms=max(values),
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
    for ext in ("ttf", "otf", "woff2"):
        for font_path in sorted(output_root.rglob(f"*.{ext}")):
            if font_path.suffix == ".woff2":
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
    styles: tuple[str, ...],
    is_ribbi: bool,
) -> tuple[RunMeasurement, Path]:
    shutil.rmtree(work_dir, ignore_errors=True)
    src_dir = work_dir / "sources"
    out_dir = work_dir / "fonts"
    shutil.copytree(source_tree, src_dir, symlinks=True)
    sources_pin = fingerprint_sources(src_dir)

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
            f"gftools.builder --no-ninja failed ({mode}): {gen_res.stderr}"
        )

    ninja_text = (src_dir / "build.ninja").read_text(encoding="utf-8")
    graph = parse_ninja_graph(ninja_text)

    ninja_targets: list[str] = []
    if is_ribbi:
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
            ninja_log_path.read_text(encoding="utf-8"),
            graph.target_to_rule,
        )
        if ninja_log_path.is_file()
        else {}
    )
    counts, files = _collect_output_inventory(
        out_dir, ("variable", "ttf", "otf", "webfonts")
    )
    expected = expected_artifact_inventory(
        styles, layout="gftools", include_webfonts=build_webfont
    )
    inventory_validation = validate_output_inventory(out_dir, expected)
    measurement = RunMeasurement(
        mode=mode,
        source_origin=source_origin,
        git_sha=git_sha,
        worker_budget=worker_budget,
        wall_seconds=round(wall_seconds, 3),
        child_user_seconds=round(cpu1[0] - cpu0[0], 3) if cpu0 and cpu1 else None,
        child_system_seconds=round(cpu1[1] - cpu0[1], 3) if cpu0 and cpu1 else None,
        compiler_route="gftools-standalone",
        sources_sha256=sources_pin,
        output_counts=counts,
        output_files=files,
        inventory_validation=inventory_validation,
        graph_edges=graph.total_edges,
        rule_counts=graph.rule_counts,
        operation_timings_ms={k: asdict(v) for k, v in op_timings.items()},
        phase_timings_seconds={
            "graph_gen": round(gen_seconds, 3),
            "ninja": round(ninja_seconds, 3),
            "meta": round(meta_seconds, 3),
        },
        notes=[f"meta_updated={meta_count}"],
    )
    return measurement, out_dir


def _parse_cache_events(log_text: str) -> dict[str, Any]:
    hits = sorted(set(re.findall(r"Cache hit: stage=([a-z0-9_-]+)", log_text)))
    misses = sorted(set(re.findall(r"Cache miss: stage=([a-z0-9_-]+)", log_text)))
    return {"stage_hits": hits, "stage_misses": misses}


def _extract_compiler_route(
    cache_data: dict[str, Any] | None,
    log_text: str,
) -> str | None:
    if isinstance(cache_data, dict):
        base = cache_data.get("base")
        if isinstance(base, dict) and isinstance(base.get("compiler_route"), str):
            return cast("str", base["compiler_route"])
    matches = re.findall(r"Compiler route:\s*([a-z0-9_-]+)", log_text)
    if matches:
        return matches[-1]
    return None


def _run_maple_build(
    code_root: Path,
    work_dir: Path,
    *,
    mode: str,
    source_origin: str,
    git_sha: str,
    worker_budget: int,
    styles: tuple[str, ...],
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
    sources_pin = fingerprint_sources(code_root / "sources")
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
    expected = expected_artifact_inventory(styles, layout="maple")
    inventory_validation = validate_output_inventory(out_dir, expected)
    combined_log = f"{res.stdout}\n{res.stderr}"
    cache_summary = _parse_cache_events(combined_log)
    cache_data: dict[str, Any] | None = None
    cache_file = out_dir / "build-cache.json"
    if cache_file.is_file():
        cache_data = json.loads(cache_file.read_text(encoding="utf-8"))
        if isinstance(cache_data, dict):
            base = cache_data.get("base")
            if isinstance(base, dict) and "schema" in base:
                cache_summary["cache_schema"] = base["schema"]
            cache_summary["recorded_stages"] = sorted(
                cache_data.get("stages", {}).keys()
            )
    compiler_route = _extract_compiler_route(cache_data, combined_log)
    if compiler_route is not None:
        cache_summary["compiler_route"] = compiler_route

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
            compiler_route=compiler_route,
            sources_sha256=sources_pin,
            output_counts=counts,
            output_files=files,
            inventory_validation=inventory_validation,
            cache_summary=cache_summary,
            notes=notes,
        ),
        out_dir,
    )


def _shape_probes(font_path: Path, font: TTFont) -> dict[str, list[dict[str, Any]]]:
    blob = hb.Blob.from_file_path(str(font_path))
    face = hb.Face(blob)
    hb_font = hb.Font(face)
    results: dict[str, list[dict[str, Any]]] = {}
    for label, text, features in SHAPING_PROBES:
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(hb_font, buf, features)
        results[label] = [
            {
                "glyph": font.getGlyphName(info.codepoint),
                "cluster": int(info.cluster),
                "x_advance": int(pos.x_advance),
                "y_advance": int(pos.y_advance),
                "x_offset": int(pos.x_offset),
                "y_offset": int(pos.y_offset),
            }
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
        ]
    return results


def _extract_stat_summary(font: TTFont) -> dict[str, Any] | None:
    if "STAT" not in font:
        return None
    table = font["STAT"].table
    name_table = font["name"]
    axes = [
        {
            "tag": axis.AxisTag,
            "name": name_table.getDebugName(axis.AxisNameID),
            "ordering": axis.AxisOrdering,
        }
        for axis in table.DesignAxisRecord.Axis
    ]
    values = []
    if table.AxisValueArray:
        for val in table.AxisValueArray.AxisValue:
            entry: dict[str, Any] = {
                "format": val.Format,
                "axis_index": val.AxisIndex,
                "flags": val.Flags,
                "name": name_table.getDebugName(val.ValueNameID),
            }
            if hasattr(val, "Value"):
                entry["value"] = float(val.Value)
            if hasattr(val, "LinkedValue"):
                entry["linked_value"] = float(val.LinkedValue)
            values.append(entry)
    return {"axes": axes, "values": values}


def _extract_glyph_geometry_from_set(
    glyph_order: list[str],
    glyph_set: Any,
) -> dict[str, tuple[tuple[float, float, float, float] | None, float, float, int]]:
    geometry: dict[
        str, tuple[tuple[float, float, float, float] | None, float, float, int]
    ] = {}
    for gname in glyph_order:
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


def _extract_glyph_geometry(
    font: TTFont,
) -> dict[str, tuple[tuple[float, float, float, float] | None, float, float, int]]:
    """Return per-glyph (bbox, abs_area, signed_area, contour_count) from outlines."""
    return _extract_glyph_geometry_from_set(font.getGlyphOrder(), font.getGlyphSet())


def _extract_vf_instance_geometry(font: TTFont) -> dict[str, str] | None:
    """Sample non-default variable-axis instances into outline geometry digests."""
    if "fvar" not in font:
        return None
    wght_axis = next((a for a in font["fvar"].axes if a.axisTag == "wght"), None)
    if wght_axis is None:
        return None
    probe_weights = [
        w
        for w in (200.0, 700.0)
        if wght_axis.minValue <= w <= wght_axis.maxValue and w != wght_axis.defaultValue
    ]
    if not probe_weights:
        return None
    glyph_order = font.getGlyphOrder()
    sample_digests: dict[str, str] = {}
    for weight in probe_weights:
        var_glyph_set = font.getGlyphSet(location={"wght": weight})
        geom = _extract_glyph_geometry_from_set(glyph_order, var_glyph_set)
        payload = json.dumps(
            [[g, geom[g]] for g in glyph_order], separators=(",", ":")
        ).encode("utf-8")
        sample_digests[f"wght={int(weight)}"] = _sha256_bytes(payload)
    return sample_digests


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
        payloads["cff_data"] = {
            "version": getattr(top_dict, "version", None),
            "isFixedPitch": getattr(top_dict, "isFixedPitch", None),
            "ItalicAngle": getattr(top_dict, "ItalicAngle", None),
            "BlueValues": list(getattr(private, "BlueValues", []))
            if private is not None
            else None,
            "StemSnapH": list(getattr(private, "StemSnapH", []))
            if private is not None
            else None,
            "StemSnapV": list(getattr(private, "StemSnapV", []))
            if private is not None
            else None,
            "StdHW": getattr(private, "StdHW", None) if private is not None else None,
            "StdVW": getattr(private, "StdVW", None) if private is not None else None,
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
    full_records: list[Any] = []
    total_tuples = 0
    for gname in font.getGlyphOrder():
        variations = gvar.variations.get(gname) or []
        if not variations:
            continue
        glyph_tuples = []
        for var in variations:
            axes_key = [
                [axis, [round(float(x), 6) for x in tent]]
                for axis, tent in sorted(var.axes.items())
            ]
            coords = [
                None if pt is None else [int(pt[0]), int(pt[1])]
                for pt in var.coordinates
            ]
            glyph_tuples.append([axes_key, coords])
        glyph_tuples.sort(key=lambda item: item[0])
        total_tuples += len(glyph_tuples)
        full_records.append([gname, glyph_tuples])
    digest = _sha256_bytes(
        json.dumps(full_records, separators=(",", ":")).encode("utf-8")
    )
    return {
        "varied_glyphs": len(full_records),
        "total_tuples": total_tuples,
        "support_and_deltas_sha256": digest,
    }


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
        os2 = cast("Any", font["OS/2"])
        head = cast("Any", font["head"])
        hhea = cast("Any", font["hhea"])
        post = cast("Any", font["post"])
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
            "vf_instance_geometry": _extract_vf_instance_geometry(font),
            "names": names,
            "os2": {
                "usWeightClass": os2.usWeightClass,
                "fsSelection": os2.fsSelection,
                "sTypoAscender": os2.sTypoAscender,
                "sTypoDescender": os2.sTypoDescender,
                "usWinAscent": os2.usWinAscent,
                "usWinDescent": os2.usWinDescent,
                "xAvgCharWidth": os2.xAvgCharWidth,
                "panose_proportion": os2.panose.bProportion,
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
                "lineGap": hhea.lineGap,
            },
            "post": {
                "isFixedPitch": post.isFixedPitch,
                "italicAngle": round(float(post.italicAngle), 3),
                "underlinePosition": post.underlinePosition,
                "underlineThickness": post.underlineThickness,
            },
            "stat": _extract_stat_summary(font),
            "fvar": fvar,
            "avar": avar,
            "gvar": _extract_gvar_summary(font),
            "meta": meta,
            "hint_payloads": _extract_hint_payloads(font),
            "shaping_probes": _shape_probes(font_path, font),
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
        "vf_instance_geometry",
        "meta",
        "hint_payloads",
    ):
        if ref[key] != cand[key]:
            diffs[key] = {"ref": ref[key], "cand": cand[key]}

    # Shaping probes (with glyph names, clusters, and positioning)
    shaping_diffs: dict[str, Any] = {}
    for probe_name in ref["shaping_probes"]:
        if ref["shaping_probes"][probe_name] != cand["shaping_probes"].get(probe_name):
            shaping_diffs[probe_name] = {
                "ref": ref["shaping_probes"][probe_name],
                "cand": cand["shaping_probes"].get(probe_name),
            }
    if shaping_diffs:
        diffs["shaping_probes"] = shaping_diffs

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
        diffs["glyph_order"] = {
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
    *,
    expected_by_ref_dir: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    validation_errors: list[str] = []
    semantic_diff_files: list[str] = []
    for ref_sub, cand_sub in dir_mapping:
        ref_dir = ref_root / ref_sub
        cand_dir = cand_root / cand_sub
        expected_names = (
            expected_by_ref_dir.get(ref_sub)
            if expected_by_ref_dir is not None
            else None
        )
        if not ref_dir.is_dir():
            validation_errors.append(f"Missing reference format dir: {ref_sub}")
            groups[ref_sub] = []
            if not cand_dir.is_dir():
                validation_errors.append(f"Missing candidate format dir: {cand_sub}")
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
        if expected_names is not None:
            expected_set = set(expected_names)
            ref_missing = sorted(expected_set - set(ref_files))
            ref_extra = sorted(set(ref_files) - expected_set)
            cand_missing = sorted(expected_set - set(cand_files))
            cand_extra = sorted(set(cand_files) - expected_set)
            if ref_missing:
                validation_errors.append(
                    f"{ref_sub}: reference missing expected files: {ref_missing}"
                )
            if ref_extra:
                validation_errors.append(
                    f"{ref_sub}: reference has unexpected files: {ref_extra}"
                )
            if cand_missing:
                validation_errors.append(
                    f"{cand_sub}: candidate missing expected files: {cand_missing}"
                )
            if cand_extra:
                validation_errors.append(
                    f"{cand_sub}: candidate has unexpected files: {cand_extra}"
                )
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
        semantic_diff_files.extend(
            f"{ref_sub}/{item['file']}"
            for item in group
            if not item["identical_semantics"]
        )
        groups[ref_sub] = group
    return {
        "artifact_set_valid": not validation_errors,
        "all_identical_semantics": not semantic_diff_files and not validation_errors,
        "validation_errors": validation_errors,
        "semantic_diff_files": semantic_diff_files,
        "formats": groups,
    }


def _add_temp_worktree(repo_root: Path, git_ref: str, dest: Path) -> str:
    sha = _git_output(repo_root, "rev-parse", git_ref)
    if sha == "unknown":
        raise RuntimeError(f"Could not resolve git ref: {git_ref}")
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
        description="Reproducible fail-closed gftools vs Maple build comparison."
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=max(1, os.cpu_count() or 1),
        help="Shared worker budget for Ninja and Maple ProcessPool.",
    )
    parser.add_argument(
        "--styles",
        type=str,
        default=None,
        help="Optional comma-separated style set: full 16 styles or exact RIBBI set (any order).",
    )
    parser.add_argument(
        "--modes",
        type=str,
        default="legacy-variable,pre-provider-887,matched-source-equal,candidate,candidate-raw,warm-partial",
        help=(
            "Comma-separated modes: legacy-variable, legacy-variable-full, "
            "pre-provider-887, matched-source-equal, candidate, "
            "candidate-raw, warm-partial"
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
        help="Optional path to write full JSON report.",
    )
    args = parser.parse_args(argv)

    try:
        styles, is_ribbi = parse_and_validate_styles(args.styles)
        modes = parse_and_validate_modes(args.modes)
    except ValueError as exc:
        sys.stderr.write(f"Validation error: {exc}\n")
        return 2

    repo_root = Path(__file__).resolve().parents[1]
    head_sha = _git_output(repo_root, "rev-parse", "HEAD")

    report: dict[str, Any] = {
        "environment": collect_environment_info(repo_root, args.workers),
        "styles": list(styles),
        "is_ribbi_subset": is_ribbi,
        "modes": modes,
        "runs": {},
        "comparisons": {
            "strict_same_source": {},
            "historical_diagnostic": {},
        },
        "status": {"passed": False, "failures": []},
    }

    worktrees: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="maple-compare-") as tmp:
        tmp_root = Path(tmp)
        out_dirs: dict[str, Path] = {}
        measurements: dict[str, RunMeasurement] = {}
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
                        is_ribbi=is_ribbi,
                    )
                    report["runs"]["legacy-variable-full"] = asdict(m)
                    measurements["legacy-variable-full"] = m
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
                        is_ribbi=is_ribbi,
                    )
                    report["runs"]["legacy-variable"] = asdict(m)
                    measurements["legacy-variable"] = m
                    out_dirs["legacy-variable"] = d

            if "pre-provider-887" in modes:
                wt_pre = tmp_root / "wt-pre-provider-887"
                pre_sha = _add_temp_worktree(repo_root, args.pre_provider_ref, wt_pre)
                worktrees.append(wt_pre)
                report["environment"]["pre_provider_887_sources_sha256"] = (
                    fingerprint_sources(wt_pre / "sources")
                )
                extra = ["--googlefonts", "--no-cache"]
                if is_ribbi:
                    extra.append("--least-styles")
                m, d = _run_maple_build(
                    wt_pre,
                    tmp_root / "run-pre-provider-887",
                    mode="pre-provider-887",
                    source_origin="immutable-pre-provider-887",
                    git_sha=pre_sha,
                    worker_budget=args.workers,
                    styles=styles,
                    extra_args=extra,
                )
                report["runs"]["pre-provider-887"] = asdict(m)
                measurements["pre-provider-887"] = m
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
                    is_ribbi=is_ribbi,
                )
                report["runs"]["matched-source-equal"] = asdict(m)
                measurements["matched-source-equal"] = m
                out_dirs["matched-source-equal"] = d

            for mode_name, base_cli in (
                ("candidate", ["--googlefonts", "--no-cache"]),
                (
                    "candidate-raw",
                    [
                        "--format",
                        "variable,ttf,otf",
                        "--no-hinted",
                        "--no-nf",
                        "--no-cache",
                    ],
                ),
            ):
                if mode_name not in modes:
                    continue
                extra = list(base_cli)
                if is_ribbi:
                    extra.append("--least-styles")
                m, d = _run_maple_build(
                    repo_root,
                    tmp_root / f"run-{mode_name}",
                    mode=mode_name,
                    source_origin="current-worktree",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    styles=styles,
                    extra_args=extra,
                )
                report["runs"][mode_name] = asdict(m)
                measurements[mode_name] = m
                out_dirs[mode_name] = d

            # Compare cold benchmark artifacts BEFORE warm-partial mutates candidate outputs.
            maple_expected = expected_artifact_inventory(styles, layout="maple")
            gftools_expected = expected_artifact_inventory(styles, layout="gftools")

            pair_specs: list[
                tuple[
                    str,
                    str,
                    str,
                    tuple[tuple[str, str], ...],
                    dict[str, list[str]],
                    bool,
                ]
            ] = [
                (
                    "candidate_raw_vs_candidate",
                    "candidate-raw",
                    "candidate",
                    (("Variable", "Variable"), ("TTF", "TTF"), ("OTF", "OTF")),
                    maple_expected,
                    True,
                ),
                (
                    "pre_provider_887_vs_candidate_raw",
                    "pre-provider-887",
                    "candidate-raw",
                    (("Variable", "Variable"), ("TTF", "TTF"), ("OTF", "OTF")),
                    maple_expected,
                    True,
                ),
                (
                    "pre_provider_887_vs_candidate",
                    "pre-provider-887",
                    "candidate",
                    (("Variable", "Variable"), ("TTF", "TTF"), ("OTF", "OTF")),
                    maple_expected,
                    False,
                ),
                (
                    "legacy_variable_vs_candidate",
                    "legacy-variable",
                    "candidate",
                    (("variable", "Variable"), ("ttf", "TTF"), ("otf", "OTF")),
                    gftools_expected,
                    False,
                ),
                (
                    "matched_source_equal_vs_candidate",
                    "matched-source-equal",
                    "candidate",
                    (("variable", "Variable"), ("ttf", "TTF"), ("otf", "OTF")),
                    gftools_expected,
                    False,
                ),
            ]
            for (
                label,
                ref_key,
                cand_key,
                mapping,
                exp_map,
                strict_if_same_src,
            ) in pair_specs:
                if ref_key not in out_dirs or cand_key not in out_dirs:
                    continue
                same_sources = (
                    measurements[ref_key].sources_sha256
                    == measurements[cand_key].sources_sha256
                )
                comp = compare_artifact_dirs(
                    out_dirs[ref_key],
                    out_dirs[cand_key],
                    mapping,
                    expected_by_ref_dir=exp_map,
                )
                comp["same_sources"] = same_sources
                comp["ref_git_sha"] = measurements[ref_key].git_sha
                comp["cand_git_sha"] = measurements[cand_key].git_sha
                bucket = (
                    "strict_same_source"
                    if strict_if_same_src and same_sources
                    else "historical_diagnostic"
                )
                report["comparisons"][bucket][label] = comp

            if "warm-partial" in modes and "candidate" in out_dirs:
                warm_args = ["--googlefonts", "--cache"]
                if is_ribbi:
                    warm_args.append("--least-styles")
                m_warm, _ = _run_maple_build(
                    repo_root,
                    tmp_root / "run-candidate",
                    mode="candidate-warm",
                    source_origin="current-worktree",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    styles=styles,
                    extra_args=warm_args,
                    clean=False,
                )
                report["runs"]["candidate-warm"] = asdict(m_warm)
                measurements["candidate-warm"] = m_warm

                shutil.rmtree(out_dirs["candidate"] / "OTF", ignore_errors=True)
                m_partial, _ = _run_maple_build(
                    repo_root,
                    tmp_root / "run-candidate",
                    mode="candidate-partial-otf",
                    source_origin="current-worktree",
                    git_sha=head_sha,
                    worker_budget=args.workers,
                    styles=styles,
                    extra_args=warm_args,
                    clean=False,
                )
                report["runs"]["candidate-partial-otf"] = asdict(m_partial)
                measurements["candidate-partial-otf"] = m_partial
        finally:
            for wt in worktrees:
                _remove_temp_worktree(repo_root, wt)

    failures: list[str] = []
    if not report["runs"]:
        failures.append("No benchmark runs were executed.")
    for mode_name, run_data in report["runs"].items():
        inv = run_data.get("inventory_validation", {})
        if not inv.get("valid", False):
            failures.append(
                f"Run '{mode_name}' failed inventory validation: {inv.get('errors')}"
            )
    for bucket in ("strict_same_source", "historical_diagnostic"):
        for label, comp in report["comparisons"][bucket].items():
            if not comp.get("artifact_set_valid", False):
                failures.append(
                    f"Comparison '{label}' failed artifact set validation: {comp.get('validation_errors')}"
                )
            if bucket == "strict_same_source" and not comp.get(
                "all_identical_semantics", False
            ):
                failures.append(
                    f"Strict same-source comparison '{label}' detected semantic diffs: {comp.get('semantic_diff_files')}"
                )

    report["status"] = {"passed": not failures, "failures": failures}
    serialized = json.dumps(report, indent=2, sort_keys=False)
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(serialized, encoding="utf-8")
    else:
        sys.stdout.write(serialized + "\n")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
