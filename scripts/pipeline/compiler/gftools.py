"""Stage Designspaces and run gftools once for the requested base formats."""

from __future__ import annotations

import errno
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

from scripts.font_ops.fonttools import load_font
from scripts.utils.files import TEMP_DIR, staging_dir
from scripts.utils.logging import gftools_log

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from scripts.font_ops.designspace import SourceStyle
    from scripts.pipeline.cache import InstanceUfoCache


def _vf_filename(style: SourceStyle) -> str:
    return f"{style}[wght].ttf"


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


@contextmanager
def _workspace(preferred: Path, name: str) -> Generator[Path]:
    """gftools 0.9.97 interpolates its private absolute temp filenames unquoted."""
    safe_path = re.compile(r"[\w./:\\~-]+")
    for path in (preferred, TEMP_DIR):
        parent = path.resolve()
        if not safe_path.fullmatch(str(parent)):
            continue
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        if os.access(parent, os.W_OK):
            with staging_dir(parent / "gftools" / name) as root:
                yield root
            return

    # Never clear a shared directory when the checkout path requires a fallback.
    fallback = (
        Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "Temp"
        if os.name == "nt"
        else Path("/tmp")
    )
    for parent in (Path(tempfile.gettempdir()), fallback):
        parent = parent.resolve()
        if not safe_path.fullmatch(str(parent)):
            continue
        try:
            workspace = tempfile.TemporaryDirectory(prefix=f"maple-{name}-", dir=parent)
        except OSError:
            continue
        with workspace as directory:
            yield Path(directory)
        return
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


def _move_file(source: Path, target: Path) -> None:
    """Move a temp output into place without copying on the same filesystem."""
    try:
        os.replace(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        shutil.copyfile(source, target)
        source.unlink()


def _finalize_variable(source: Path, output: Path, weights: dict[str, float]) -> None:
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
    _move_file(source, output)


def _run_gftools(root: Path, config_path: Path) -> None:
    env = os.environ.copy()
    env.update(dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(root)))
    for key, path in (
        ("PYTHONPATH", Path(__file__).resolve().parents[3]),
        ("PATH", Path(sys.executable).parent),
    ):
        env[key] = os.pathsep.join(filter(None, (str(path), env.get(key))))
    env["PYTHONUTF8"] = "1"
    subprocess.run(
        [sys.executable, "-m", "gftools.builder", str(config_path)],
        check=True,
        cwd=root,
        env=env,
    )


def compile_googlefonts(
    source_dir: Path,
    output_dir: Path,
    products: dict[str, list[Path]],
) -> None:
    """Run the unmodified distribution recipe in isolation from other build outputs."""
    with _workspace(output_dir, "googlefonts") as root:
        source = root / "sources"
        source.mkdir()
        shutil.copyfile(source_dir / "config.yaml", source / "config.yaml")
        for path in source_dir.glob("*.designspace"):
            document = DesignSpaceDocument.fromfile(path.resolve())
            for src in document.sources:
                if src.path is None:
                    raise ValueError(
                        f"Designspace source is missing its UFO path: {path}"
                    )
                src.filename = Path(src.path).resolve().as_posix()
                src.path = None
            for inst in document.instances:
                if inst.filename is not None:
                    inst.path = None
            document.write(source / path.name)
        _run_gftools(root, source / "config.yaml")
        for fmt, paths in products.items():
            for target in paths:
                name = target.name
                if fmt == "variable":
                    name = (
                        "MapleMono-Italic" if target.stem == "italic" else "MapleMono"
                    ) + "[wght].ttf"
                target.parent.mkdir(parents=True, exist_ok=True)
                _move_file(root / "fonts" / fmt / name, target)


def compile_formats(
    sources: dict[SourceStyle, Path],
    build_formats: Sequence[str],
    *,
    output_dir: Path,
    width_transform: tuple[int, int] | None,
    target_styles: Sequence[str] | None = None,
    instance_cache: InstanceUfoCache | None = None,
    instance_cache_key: str | None = None,
    instance_inputs: list[Path] | None = None,
    instance_inputs_mtime: int | None = None,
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
        "cleanUp": False,
        "reverseOutlineDirection": True,
        "buildVariable": variable,
        "buildStatic": static,
        "buildTTF": "ttf" in build_formats,
        "buildOTF": "otf" in build_formats,
        "buildWebfont": False,
        "autohintTTF": False,
        "buildSmallCap": False,
        # fontmake's default overlap backend changes outlines and side bearings.
        "extraStaticFontmakeArgs": "--overlaps-backend pathops",
    }
    if width_transform is not None:
        width, reference = width_transform
        config["extraFontmakeArgs"] = (
            '--filter "scripts.font_ops.transform.glyph::SmartWidthThickenFilter('
            f'target_width={width},original_ref_width={reference})"'
        )
    # Keep all named VF instances/STAT values, regardless of a static style filter.
    fvar = {}
    if variable:
        stat = {}
        for style, document in documents.items():
            name = _vf_filename(style)
            stat[name], fvar[name] = _variable_metadata(document, style)
        config["stat"] = stat

    with _workspace(output_dir, "build") as root:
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
        restored_instances: set[str] = set()
        instance_dir = root / "instance_ufos"
        ninja_log_path = root / ".ninja_log"
        can_use_instance_cache = (
            static
            and instance_cache is not None
            and instance_cache.enabled
            and instance_cache_key is not None
            and instance_inputs is not None
        )
        if (
            can_use_instance_cache
            and instance_cache is not None
            and instance_cache_key is not None
            and instance_inputs is not None
        ):
            newest_ds = max(
                (root / f"{style}.designspace").stat().st_mtime_ns
                for style in documents
            )
            restored_instances = instance_cache.restore(
                instance_cache_key,
                instance_dir,
                static_names,
                instance_inputs,
                min_mtime_ns=newest_ds,
                ninja_log_path=ninja_log_path,
                inputs_mtime=instance_inputs_mtime,
            )
            if restored_instances:
                gftools_log.info(
                    "Reuse %d cached instance UFO(s)", len(restored_instances)
                )
        gftools_log.info("Compile %s with gftools", ", ".join(build_formats))
        recipe = root / "gftools.yaml"
        recipe.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        _run_gftools(root, recipe)
        if (
            can_use_instance_cache
            and instance_cache is not None
            and instance_cache_key is not None
        ):
            instance_cache.save(
                instance_cache_key,
                instance_dir,
                {
                    inst_key: basename
                    for inst_key, basename in static_names.items()
                    if inst_key not in restored_instances
                },
                ninja_log_path=ninja_log_path,
            )

        if variable:
            directory = output_dir / "variable"
            directory.mkdir(parents=True, exist_ok=True)
            for style in documents:
                name = _vf_filename(style)
                _finalize_variable(
                    root / "out/variable" / name, directory / f"{style}.ttf", fvar[name]
                )
        for fmt in ("ttf", "otf"):
            if fmt in build_formats:
                directory = output_dir / fmt
                directory.mkdir(parents=True, exist_ok=True)
                for key, name in static_names.items():
                    _move_file(
                        root / "out" / fmt / f"{key}.{fmt}", directory / f"{name}.{fmt}"
                    )
