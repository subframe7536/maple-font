"""Stage Designspaces and run gftools once for the requested base formats."""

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
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import yaml
from fontTools.designspaceLib import DesignSpaceDocument

from scripts.font_ops.fonttools import load_font
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from scripts.font_ops.designspace import SourceStyle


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


def _fontmake_args(
    width_transform: tuple[int, int] | None,
) -> str:
    args = [
        "--feature-writer None",
        "--no-generate-GDEF",
        "--no-subset",
        "--production-names",
    ]
    if width_transform is not None:
        width, reference = width_transform
        args.append(
            f'--filter "scripts.font_ops.transform::SmartWidthThickenFilter(target_width={width},original_ref_width={reference})"'
        )
    return " ".join(args)


def _variable_metadata(
    document: DesignSpaceDocument, style: SourceStyle
) -> tuple[list[dict[str, Any]], dict[str, float]]:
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
        {name: weight for weight, name in instances},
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


def _collect_variable(source: Path, output: Path, weights: dict[str, float]) -> None:
    # gftools 0.9.97 supplies all eight names and PostScript IDs, even with
    # --least-styles. Rebuilding fvar with gen_fvar_instances discards those IDs.
    # Its standard 400/700 coordinates can still disagree with a custom mapping.
    with load_font(source) as font:
        instances = font["fvar"].instances
        names = [font["name"].getDebugName(i.subfamilyNameID) or "" for i in instances]
        if len(names) != len(weights) or set(names) != weights.keys():
            raise ValueError(f"Unexpected gftools instances in {source.name}: {names}")
        changed = False
        for instance, name in zip(instances, names, strict=True):
            if instance.coordinates["wght"] != weights[name]:
                instance.coordinates["wght"] = weights[name]
                changed = True
        if changed:
            font.save(output)
            return
    shutil.copyfile(source, output)


def _run_builder(root: Path, config: dict[str, Any], workers: int) -> None:
    (root / "gftools.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
    )
    env = os.environ.copy()
    env.update(dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(root)))
    for key, path in (
        ("PYTHONPATH", Path(__file__).resolve().parents[2]),
        ("PATH", Path(sys.executable).parent),
    ):
        env[key] = os.pathsep.join(filter(None, (str(path), env.get(key))))
    env["PYTHONUTF8"] = "1"
    with builder_jobserver(root, workers) as flags:
        env["MAKEFLAGS"] = flags
        subprocess.run(
            [sys.executable, "-m", "gftools.builder", "gftools.yaml"],
            check=True,
            cwd=root,
            env=env,
        )


def compile_fontmake_formats(
    sources: dict[SourceStyle, Path],
    build_formats: Sequence[str],
    *,
    output_dir: Path,
    width_transform: tuple[int, int] | None,
    target_styles: Sequence[str] | None = None,
    worker_budget: int = 1,
) -> None:
    documents = {
        style: DesignSpaceDocument.fromfile(path.resolve())
        for style, path in sources.items()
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
        "extraFontmakeArgs": _fontmake_args(width_transform),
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
        prefix="maple-gf-", dir=_workspace_parent(output_dir)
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
        # More slots than available outputs cannot increase parallelism.
        output_count = len(documents) * variable + len(static_names) * sum(
            fmt != "variable" for fmt in build_formats
        )
        workers = max(1, min(worker_budget, output_count))
        logger.info(
            "Compile %s with gftools (%d workers)", ", ".join(build_formats), workers
        )
        _run_builder(root, config, workers)

        if variable:
            directory = output_dir / "variable"
            directory.mkdir(parents=True, exist_ok=True)
            for style in documents:
                name = _vf_filename(style)
                _collect_variable(
                    root / "out/variable" / name, directory / f"{style}.ttf", fvar[name]
                )
        for fmt in ("ttf", "otf"):
            if fmt in build_formats:
                directory = output_dir / fmt
                directory.mkdir(parents=True, exist_ok=True)
                for key, name in static_names.items():
                    shutil.copyfile(
                        root / "out" / fmt / f"{key}.{fmt}", directory / f"{name}.{fmt}"
                    )
