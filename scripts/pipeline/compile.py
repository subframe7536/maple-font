"""Compile the committed Designspace sources with gftools.

One gftools run builds every requested base format (variable, TTF, OTF), so this
is shared by the ``variable``, ``ttf`` and ``otf`` outputs.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import yaml
from fontTools.designspaceLib import DesignSpaceDocument
from gftools.scripts.gen_fvar_instances import gen_fvar_instances

from scripts.config.normalize import normalize_feature_freeze
from scripts.feature.apply import prepare_designspace_features
from scripts.feature.compiler import generate_fea_string
from scripts.font_ops.designspace import (
    SourceStyle,
    materialize_prepared_source,
    prepare_designspace_source,
    read_canonical_designspace_vertical_metric,
)
from scripts.font_ops.fonttools import load_font
from scripts.pipeline.cache import CompileCache
from scripts.pipeline.outputs import (
    OUT,
    SRC,
    TEMP,
    base_inputs,
    base_key,
    feature_file,
    static_files,
    target_styles,
)
from scripts.utils.hashing import hash_json
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)
from scripts.utils.process import create_process_executor

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.outputs import Output


@dataclass(frozen=True)
class FontmakeSourceJob:
    source_path: str
    style: SourceStyle
    workspace: str
    feature_file_path: str
    issue_fea_dir: str
    font_config: ResolvedConfig
    target_width: int | None
    original_ref_width: int
    weight_mapping: dict[str, int]
    line_height: float


@dataclass(frozen=True)
class PreparedFontmakeSource:
    style: SourceStyle
    designspace_path: str
    vertical_metric: tuple[int, int]


@dataclass(frozen=True)
class FontmakeBuildContext:
    temp_path: Path
    raw_variable_dir: Path
    raw_ttf_dir: Path
    raw_otf_dir: Path
    sources: tuple[PreparedFontmakeSource, ...]
    width_transform: tuple[int, int] | None = None


def can_use_canonical_source(job: FontmakeSourceJob) -> bool:
    """Return True when build settings leave committed Designspace/UFO inputs untouched."""
    config = job.font_config
    freeze_config = normalize_feature_freeze(
        config.feature_freeze,
        config.enable_ligature,
    )
    has_no_freeze_overrides = freeze_config.get("calt") == "1" and all(
        value == "0" for tag, value in freeze_config.items() if tag != "calt"
    )
    return (
        job.target_width is None
        and job.line_height == 1
        and not config.apply_fea_file
        and not config.feature.standard_zero
        and has_no_freeze_overrides
        and config.enable_ligature
        and not config.feature.normal
        and config.infinite_arrow
        and not config.remove_tag_liga
    )


def _try_canonical_source(job: FontmakeSourceJob) -> PreparedFontmakeSource | None:
    if not can_use_canonical_source(job):
        return None
    expected_fea = generate_fea_string(
        is_italic=job.style == "italic",
        is_cn=False,
        is_normal=False,
        is_calt=True,
        enable_infinite=True,
        enable_tag=True,
        remove_italic_calt=False,
    )
    vertical_metric = read_canonical_designspace_vertical_metric(
        job.source_path,
        expected_fea,
        job.weight_mapping,
        job.font_config.family_name,
    )
    if vertical_metric is None:
        return None
    logger.debug("Reuse canonical source: %s", Path(job.source_path).name)
    return PreparedFontmakeSource(
        job.style,
        str(Path(job.source_path).resolve()),
        vertical_metric,
    )


def build_fontmake_source_job(job: FontmakeSourceJob) -> PreparedFontmakeSource:
    set_log_task("prepare")
    canonical = _try_canonical_source(job)
    if canonical is not None:
        return canonical

    logger.debug("Prepare source: %s", Path(job.source_path).name)
    prepared = prepare_designspace_source(
        job.source_path,
        job.style,
        target_width=job.target_width,
        original_ref_width=job.original_ref_width,
        weight_mapping=job.weight_mapping,
        line_height=job.line_height,
        family_name=job.font_config.family_name,
    )
    prepare_designspace_features(
        job.font_config,
        prepared.designspace,
        issue_fea_dir=job.issue_fea_dir,
        is_italic=job.style == "italic",
        fea_path=job.feature_file_path,
    )
    return PreparedFontmakeSource(
        job.style,
        str(materialize_prepared_source(prepared, job.workspace)),
        prepared.vertical_metric,
    )


def prepare_fontmake_sources(
    font_config: ResolvedConfig,
    executor: Executor | None = None,
) -> FontmakeBuildContext:
    """Prepare committed Designspace/UFO sources for later format tasks."""
    started_at = log_task(TaskName.PREPARE, "Prepare font sources")
    source_dir = SRC
    temp_path = TEMP / "fontmake"
    raw_variable_dir = temp_path / "variable"
    raw_ttf_dir = temp_path / "ttf"
    raw_otf_dir = temp_path / "otf"
    source_specs: tuple[tuple[Path, SourceStyle], ...] = (
        (source_dir / "MapleMono.designspace", "regular"),
        (source_dir / "MapleMono-Italic.designspace", "italic"),
    )

    prepared_dir = temp_path / "prepared"
    shutil.rmtree(prepared_dir, ignore_errors=True)
    temp_path.mkdir(parents=True, exist_ok=True)
    target_width = (
        font_config.get_target_width() if font_config.get_width_name() else None
    )
    jobs = [
        FontmakeSourceJob(
            source_path=str(source_path),
            style=style,
            workspace=str(temp_path / "prepared" / style),
            feature_file_path=str(feature_file(style == "italic")),
            issue_fea_dir=str(OUT),
            font_config=font_config,
            target_width=target_width,
            original_ref_width=font_config.glyph_width,
            weight_mapping=font_config.weight_mapping,
            line_height=font_config.line_height,
        )
        for source_path, style in source_specs
    ]
    try:
        if executor is None:
            with create_process_executor(
                max_workers=len(jobs), fallback_to_threads=True
            ) as process_executor:
                prepared_sources = tuple(
                    process_executor.map(build_fontmake_source_job, jobs)
                )
        else:
            prepared_sources = tuple(executor.map(build_fontmake_source_job, jobs))
    except Exception:
        shutil.rmtree(prepared_dir, ignore_errors=True)
        raise

    context = FontmakeBuildContext(
        temp_path,
        raw_variable_dir,
        raw_ttf_dir,
        raw_otf_dir,
        prepared_sources,
        (target_width, font_config.glyph_width) if target_width is not None else None,
    )
    log_task_complete(started_at, f"{len(prepared_sources)} sources")
    return context


@contextmanager
def builder_jobserver(root: Path, workers: int) -> Generator[str]:
    # The jobserver protocol gives the child one implicit slot.
    slots = max(0, workers - 1)
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateSemaphoreW
        create.argtypes = (
            wintypes.LPVOID,
            wintypes.LONG,
            wintypes.LONG,
            wintypes.LPCWSTR,
        )
        create.restype = wintypes.HANDLE
        name = f"maple-{uuid4().hex}"
        handle = create(None, slots, max(1, slots), name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield f"-j --jobserver-auth={name}"
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
    else:
        fifo = root / "jobserver"
        os.mkfifo(fifo, 0o600)
        fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        try:
            os.write(fd, b"+" * slots)
            yield f"-j --jobserver-auth=fifo:{fifo}"
        finally:
            os.close(fd)


def _vf_filename(style: SourceStyle) -> str:
    return f"{style}[wght].ttf"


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


def _variable_metadata(
    document: DesignSpaceDocument, style: SourceStyle
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Use user coordinates, rather than mapped master coordinates, for both tables."""
    axis = next(axis for axis in document.axes if axis.tag == "wght")
    axis_name = axis.name
    if not axis_name:
        raise ValueError("Weight axis needs a designspace name")
    instances = sorted(
        (
            (
                instance.getFullUserLocation(document)[axis_name],
                instance.styleName,
            )
            for instance in document.instances
            if instance.styleName
            and instance.lib.get("com.schriftgestaltung.export", True)
        ),
        key=lambda item: item[0],
    )
    if not instances:
        raise ValueError(
            "Variable designspace needs at least one exportable named instance"
        )
    weights = [
        {"name": name.removesuffix("Italic").strip() or "Regular", "value": weight}
        for weight, name in instances
    ]
    bold = next((value["value"] for value in weights if value["name"] == "Bold"), None)
    for value in weights:
        if value["value"] == axis.default:
            value["flags"] = 2
            if bold is not None and bold != axis.default:
                value["linkedValue"] = bold
    italic = (
        {"name": "Italic", "value": 1}
        if style == "italic"
        else {"name": "Roman", "value": 0, "linkedValue": 1, "flags": 2}
    )
    return (
        [
            {"name": "Weight", "tag": "wght", "values": weights},
            {"name": "Italic", "tag": "ital", "values": [italic]},
        ],
        [{"name": name, "coordinates": {"wght": weight}} for weight, name in instances],
    )


def _workspace_parent(preferred: Path) -> Path:
    """gftools 0.9.97 interpolates its private absolute temp filenames unquoted."""
    candidates = [preferred, Path(tempfile.gettempdir())]
    if os.name == "nt":
        candidates.append(Path(os.environ["SYSTEMROOT"]) / "Temp")
    else:
        candidates.append(Path("/tmp"))
    for path in candidates:
        if re.fullmatch(r"[\w./:\\~-]+", str(path.resolve())):
            path.mkdir(parents=True, exist_ok=True)
            if os.access(path, os.W_OK):
                return path.resolve()
    raise RuntimeError(
        "gftools needs a writable temporary directory without shell metacharacters"
    )


def _stage_designspace(
    document: DesignSpaceDocument, target: Path, target_styles: Sequence[str] | None
) -> dict[str, str]:
    """Stage only XML; keep original UFOs read-only, even across Windows drives."""
    for source in document.sources:
        if source.path is None:
            raise ValueError("Designspace source is missing its UFO path")
        source.filename = Path(source.path).resolve().as_posix()
        source.path = None  # Do not ask designspaceLib to relativize across drives.

    outputs = {}
    selected = []
    for i, instance in enumerate(document.instances):
        if not instance.lib.get("com.schriftgestaltung.export", True):
            continue
        style = (instance.styleName or "").replace(" ", "")
        if target_styles is not None and style not in target_styles:
            continue
        if not instance.familyName or not style:
            raise ValueError("Static instance needs a family and style name")
        basename = f"{instance.familyName.replace(' ', '')}-{style}"
        if Path(basename).name != basename or "/" in basename or "\\" in basename:
            raise ValueError(f"Invalid instance filename: {basename!r}")
        # Upstream interpolates this selector into a shell command and a regex.
        # Keep custom family/style names in font metadata, never in that command.
        key = f"{target.stem}{i}"
        instance.name = key
        instance.path = str(target.parent / "instance_ufos" / f"{key}.ufo")
        selected.append(instance)
        outputs[key] = basename
    document.instances = selected
    document.write(target)
    return outputs


def compile_fontmake_formats(
    context: FontmakeBuildContext,
    build_formats: Sequence[str],
    *,
    target_styles: Sequence[str] | None = None,
    production_names: bool = True,
    worker_budget: int | None = None,
) -> None:
    if not build_formats or not context.sources:
        return
    documents = {
        source.style: DesignSpaceDocument.fromfile(
            Path(source.designspace_path).resolve()
        )
        for source in context.sources
    }
    variable = "variable" in build_formats
    static = "ttf" in build_formats or "otf" in build_formats
    config: dict[str, Any] = {
        "sources": [f"{style}.designspace" for style in documents],
        "outputDir": "out",
        "reverseOutlineDirection": True,
        "buildVariable": variable,
        "buildStatic": static,
        "buildTTF": "ttf" in build_formats,
        "buildOTF": "otf" in build_formats,
        "buildWebfont": False,
        "autohintTTF": False,
        "buildSmallCap": False,
        "extraFontmakeArgs": _provider_extra_fontmake_args(
            production_names=production_names, width_transform=context.width_transform
        ),
        "extraStaticFontmakeArgs": "--overlaps-backend pathops --optimize-cff 2",
    }
    # Keep all named VF instances/STAT values, regardless of a static style filter.
    fvar = {}
    if variable:
        stat = {}
        for style, document in documents.items():
            name = _vf_filename(style)
            stat[name], fvar[name] = _variable_metadata(document, style)
        config["stat"] = stat

    with tempfile.TemporaryDirectory(
        prefix="maple-gf-", dir=_workspace_parent(context.temp_path)
    ) as tmp:
        root = Path(tmp)
        static_names = {}
        for style, document in documents.items():
            static_names.update(
                _stage_designspace(
                    document,
                    root / f"{style}.designspace",
                    target_styles if static else None,
                )
            )
        if static and target_styles is not None:
            built_styles = {name.rsplit("-", 1)[-1] for name in static_names.values()}
            missing = set(target_styles) - built_styles
            if missing:
                raise ValueError(
                    f"No exportable designspace instances for: {', '.join(sorted(missing))}"
                )
        (root / "gftools.yaml").write_text(
            yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
        )
        env = os.environ.copy()
        env.update(dict.fromkeys(("TMPDIR", "TEMP", "TMP"), tmp))
        pythonpath = [str(Path(__file__).resolve().parents[2])]
        if existing_pythonpath := env.get("PYTHONPATH"):
            pythonpath.append(existing_pythonpath)
        env["PYTHONPATH"] = os.pathsep.join(pythonpath)
        path_entries = [str(Path(sys.executable).parent)]
        if existing_path := env.get("PATH"):
            path_entries.append(existing_path)
        env["PATH"] = os.pathsep.join(path_entries)
        env["PYTHONUTF8"] = "1"
        # More slots than available outputs cannot increase parallelism.
        output_count = len(documents) * variable + len(static_names) * sum(
            fmt != "variable" for fmt in build_formats
        )
        workers = max(1, min(worker_budget or 1, output_count))
        logger.info(
            "Compile %s with gftools (%d workers)", ", ".join(build_formats), workers
        )
        with builder_jobserver(root, workers) as flags:
            env["MAKEFLAGS"] = flags
            subprocess.run(
                [sys.executable, "-m", "gftools.builder", "gftools.yaml"],
                check=True,
                cwd=root,
                env=env,
            )

        if variable:
            context.raw_variable_dir.mkdir(parents=True, exist_ok=True)
            for style in documents:
                name = _vf_filename(style)
                # 0.9.97 runs fvarInstances concurrently with family-wide STAT.
                # Run the identical upstream operation *after* the builder exits.
                with load_font(root / "out/variable" / name) as font:
                    gen_fvar_instances(font, fvar[name])
                    font.save(context.raw_variable_dir / f"{style}.ttf")
        for fmt, directory in (
            ("ttf", context.raw_ttf_dir),
            ("otf", context.raw_otf_dir),
        ):
            if fmt in build_formats:
                directory.mkdir(parents=True, exist_ok=True)
                for key, name in static_names.items():
                    shutil.copyfile(
                        root / "out" / fmt / f"{key}.{fmt}", directory / f"{name}.{fmt}"
                    )


# Config that only changes how compiled fonts are post-processed.
_POSTPROCESS_ONLY = frozenset(
    {
        "font_version",
        "codepoint_alias",
        "legacy_thin",
        "version_str",
        "beta",
        "googlefonts",
    }
)


def raw_products(cfg: ResolvedConfig, names: Sequence[str]) -> dict[str, list[Path]]:
    """Where gftools output for each format is collected before post-processing."""
    raw = TEMP / "fontmake"
    return {
        name: (
            [raw / name / "regular.ttf", raw / name / "italic.ttf"]
            if name == "variable"
            else static_files(raw / name, cfg.family_name_compact, cfg, f".{name}")
        )
        for name in names
    }


def _compile_key(cfg: ResolvedConfig, fmt: str) -> str:
    payload: dict[str, Any] = {
        "config": {
            name: value
            for name, value in base_key(cfg).items()
            if name not in _POSTPROCESS_ONLY
        },
        "format": fmt,
    }
    if fmt != "variable":
        payload["styles"] = target_styles(cfg)
    return hash_json(payload)


def compile_fonts(
    cfg: ResolvedConfig, stale: Sequence[Output], executor: Executor
) -> None:
    """Compile every stale variable, TTF and OTF output with one gftools run.

    The raw fonts land in ``raw_products``; each output then names and tidies its own.
    """
    fonts = [output for output in stale if output.compiled]
    if not fonts:
        return
    names = [font.name for font in fonts]
    started_at = log_task(
        TaskName.GFTOOLS, "Build %s", ", ".join(font.dirname() for font in fonts)
    )
    products = raw_products(cfg, names)
    cache = CompileCache(cfg)
    keys = {name: _compile_key(cfg, name) for name in names}
    reused: list[str] = []
    missing_formats: list[str] = []
    for name in names:
        if cache.restore(keys[name], {name: products[name]}, base_inputs()):
            reused.append(name)
        else:
            missing_formats.append(name)
    if reused:
        logger.info("Reuse compiled gftools outputs: %s", ", ".join(reused))
    if missing_formats:
        prepared = prepare_fontmake_sources(cfg, executor)
        compile_fontmake_formats(
            prepared,
            missing_formats,
            target_styles=target_styles(cfg),
            worker_budget=cfg.pool_size,
        )
        for fmt in missing_formats:
            missing = [path for path in products[fmt] if not path.is_file()]
            if missing:
                raise FileNotFoundError(
                    f"gftools {fmt} did not produce: {', '.join(map(str, missing))}"
                )
            cache.save(keys[fmt], {fmt: products[fmt]})
    log_task_complete(
        started_at, ", ".join(f"{f.dirname()}: {len(products[f.name])}" for f in fonts)
    )
