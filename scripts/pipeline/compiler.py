from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from fontTools.designspaceLib import DesignSpaceDocument
from gftools.scripts.gen_fvar_instances import gen_fvar_instances

from scripts.font_ops.fonttools import load_font
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from scripts.font_ops.designspace import SourceStyle
    from scripts.pipeline.plan import BaseCompileFormat
    from scripts.pipeline.sources import FontmakeBuildContext


@contextmanager
def builder_jobserver(root: Path, workers: int) -> Iterator[str]:
    # The jobserver protocol gives the child one implicit slot.
    slots = max(0, workers - 1)
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        from uuid import uuid4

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
                float(instance.getFullUserLocation(document)[axis_name]),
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
    build_formats: tuple[BaseCompileFormat, ...],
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
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[2]), env.get("PYTHONPATH", "")]
        )
        env["PATH"] = os.pathsep.join(
            [str(Path(sys.executable).parent), env.get("PATH", "")]
        )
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
