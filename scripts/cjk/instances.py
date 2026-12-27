from __future__ import annotations

import json
import os
import threading
import unicodedata
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast

from fontTools.ttLib.scaleUpem import scale_upem

from scripts.cjk.config.models import (
    CJKBuildConfig,
    CJKMasterLocations,
    CJKWeightInstance,
)
from scripts.cjk.config.parsing import ordered_master_locations
from scripts.cjk.italic import skew_glyphs, update_italic_metadata
from scripts.cjk.master_transform import apply_source_master_transform, normalize_widths
from scripts.cjk.outlines import convert_cff_static_to_glyf
from scripts.cjk.postprocess import finalize_static_font_instance, recalculate_font
from scripts.font_ops.fonttools import (
    HeadTable,
    TTFont,
    instantiate_variable_font,
    load_font,
)
from scripts.font_ops.variable import (
    drop_font_tables,
    recalculate_font_metrics,
)
from scripts.utils.logging import logger, set_log_task
from scripts.utils.native import load_native_module
from scripts.utils.process import is_ci

if TYPE_CHECKING:
    from collections.abc import Iterable
    from concurrent.futures import Executor

    from scripts.font_ops.names import FontNameConfig


@dataclass(frozen=True)
class MasterBuildJob:
    input_path: str
    output_path: str
    axes: dict[str, float]
    static: bool = True
    optimize: bool = False
    drop_table_tags: tuple[str, ...] = ()
    target_upem: int | None = None
    transform_config: CJKBuildConfig | None = None
    convert_cff_to_glyf: bool = True


@dataclass(frozen=True)
class ItalicMasterJob:
    input_path: str
    output_path: str
    axes: dict[str, float]
    italic_angle: float
    task: str = "cjk"


@dataclass(frozen=True)
class StaticInstanceJob:
    input_path: str
    output_path: str
    coordinate: float
    name: str
    is_italic: bool
    config: CJKBuildConfig
    font_config: FontNameConfig


class StaticFontCache:
    """Worker-local cache for repeated variable font instantiation."""

    _worker: ClassVar[threading.local] = threading.local()

    @classmethod
    def _fonts(cls) -> dict[str, tuple[tuple[int, ...], TTFont]]:
        if not hasattr(cls._worker, "fonts"):
            cls._worker.fonts = {}
        return cls._worker.fonts

    @classmethod
    def _max_entries(cls) -> int:
        # Avoid holding both regular and italic CJK variable fonts in memory in CI.
        return 1 if is_ci() else 2

    @classmethod
    def get(cls, input_path: str) -> TTFont:
        fonts = cls._fonts()
        info = os.stat(input_path)
        signature = (info.st_ino, info.st_mtime_ns, info.st_size, info.st_ctime_ns)
        cached = fonts.get(input_path)
        if cached and cached[0] == signature:
            return cached[1]
        if cached:
            fonts.pop(input_path)[1].close()
        max_entries = cls._max_entries()
        # Keep at most one regular/italic pair per worker outside CI.
        while len(fonts) >= max_entries:
            fonts.pop(next(iter(fonts)))[1].close()
        font = load_font(input_path, decompile=True)
        drop_font_tables(font, ("STAT",))
        fonts[input_path] = (signature, font)
        return font

    @classmethod
    def clear(cls) -> None:
        fonts = cls._fonts()
        while fonts:
            _, (_, font) = fonts.popitem()
            font.close()


def _probe_source_font_for_native(
    font_bytes: bytes,
    *,
    need_cff2: bool,
    need_marks: bool,
) -> tuple[bool, list[int]]:
    """Read CFF2 presence and combining-mark codepoints lazily without decompiling outlines."""
    if not need_cff2 and not need_marks:
        return False, []
    with TTFont(BytesIO(font_bytes), lazy=True) as probe:
        has_cff2 = need_cff2 and "CFF2" in probe
        marks: set[int] = set()
        if need_marks and "cmap" in probe:
            for table in probe["cmap"].tables:
                if not table.isUnicode():
                    continue
                for codepoint in table.cmap:
                    if (
                        0x0300 <= codepoint <= 0x036F
                        or unicodedata.category(chr(codepoint)) == "Mn"
                    ):
                        marks.add(int(codepoint))
        return has_cff2, sorted(marks)


def _probe_source_font_path_for_native(
    font_path: Path,
    *,
    need_cff2: bool,
    need_marks: bool,
) -> tuple[bool, list[int]]:
    """Read CFF2 presence and combining-mark codepoints lazily directly from disk."""
    if not need_cff2 and not need_marks:
        return False, []
    with TTFont(font_path, lazy=True) as probe:
        has_cff2 = need_cff2 and "CFF2" in probe
        marks: set[int] = set()
        if need_marks and "cmap" in probe:
            for table in probe["cmap"].tables:
                if not table.isUnicode():
                    continue
                for codepoint in table.cmap:
                    if (
                        0x0300 <= codepoint <= 0x036F
                        or unicodedata.category(chr(codepoint)) == "Mn"
                    ):
                        marks.add(int(codepoint))
        return has_cff2, sorted(marks)


def _build_source_master_transform_spec(
    config: CJKBuildConfig,
    *,
    convert_cff_to_glyf: bool,
    zero_width_codepoints: list[int],
) -> dict[str, object]:
    tcfg = config.transform
    return {
        "target_advance_width": tcfg.target_advance_width,
        "x_scale": tcfg.x_scale,
        "y_scale": tcfg.y_scale,
        "x_shift": tcfg.x_shift,
        "y_shift": tcfg.y_shift,
        "convert_cff_to_glyf": convert_cff_to_glyf,
        "zero_width_codepoints": zero_width_codepoints,
    }


def _try_native_instantiate_masters_batch(
    vf_path: Path,
    master_entries: list[tuple[int, dict[str, float]]],
    paths: list[Path],
    *,
    drop_table_tags: tuple[str, ...],
    target_upem: int | None,
    transform_config: CJKBuildConfig | None,
    convert_cff_to_glyf: bool,
) -> bool:
    if not convert_cff_to_glyf or not master_entries:
        return False
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(
        native, "instantiate_variable_font_batch_to_files"
    ):
        return False
    has_cff2, mark_codepoints = _probe_source_font_path_for_native(
        vf_path,
        need_cff2=True,
        need_marks=transform_config is not None,
    )
    transform = (
        _build_source_master_transform_spec(
            transform_config,
            convert_cff_to_glyf=convert_cff_to_glyf,
            zero_width_codepoints=mark_codepoints,
        )
        if transform_config is not None
        else None
    )
    specs = [
        {
            "axes": dict(axes),
            "optimize": False,
            "make_static": True,
            "update_font_names": False,
            "downgrade_cff2": has_cff2,
            "remove_overlaps": False,
            "target_upem": target_upem,
            "drop_tables": list(drop_table_tags),
            "transform": transform,
        }
        for _, axes in master_entries
    ]
    native.instantiate_variable_font_batch_to_files(
        str(vf_path),
        json.dumps(specs),
        [str(p) for p in paths],
    )
    return True


def _try_native_instantiate_variable_font_job(job: MasterBuildJob) -> bool:
    if not job.convert_cff_to_glyf:
        # fontoxide-varlib always specializes CFF2 charstrings during instancing,
        # which can change command counts across masters and break Cu2QuMultiPen.
        return False
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(native, "instantiate_variable_font"):
        return False
    font_bytes = Path(job.input_path).read_bytes()
    has_cff2, mark_codepoints = _probe_source_font_for_native(
        font_bytes,
        need_cff2=job.static and job.convert_cff_to_glyf,
        need_marks=job.transform_config is not None,
    )
    transform_json: str | None = (
        json.dumps(
            _build_source_master_transform_spec(
                job.transform_config,
                convert_cff_to_glyf=job.convert_cff_to_glyf,
                zero_width_codepoints=mark_codepoints,
            )
        )
        if job.transform_config is not None
        else None
    )
    out_bytes = native.instantiate_variable_font(
        font_bytes,
        dict(job.axes),
        optimize=job.optimize,
        make_static=job.static,
        update_font_names=False,
        downgrade_cff2=has_cff2,
        remove_overlaps=False,
        target_upem=job.target_upem,
        drop_tables=list(job.drop_table_tags),
        transform_json=transform_json,
    )
    Path(job.output_path).write_bytes(out_bytes)
    return True


def instantiate_variable_font_job(job: MasterBuildJob) -> None:
    """Top-level process-pool entrypoint for source master instantiation."""
    input_path, output_path, axes = job.input_path, job.output_path, job.axes
    static, optimize = job.static, job.optimize
    target_upem, transform_config = job.target_upem, job.transform_config
    set_log_task(transform_config.locale_name.lower() if transform_config else "cjk")
    if _try_native_instantiate_variable_font_job(job):
        return
    font = load_font(input_path, decompile=True)
    try:
        logger.debug("Instantiate variable font: path=%s, axes=%s", input_path, axes)
        instance = instantiate_variable_font(
            font,
            axes,
            optimize=optimize,
            static=static,
            downgrade_cff2=static and job.convert_cff_to_glyf and "CFF2" in font,
            specialize_cff2=job.convert_cff_to_glyf,
        )
        try:
            if target_upem is not None and "head" in instance:
                source_upem = cast("HeadTable", instance["head"]).unitsPerEm
                if source_upem != target_upem:
                    logger.debug(
                        "Scale source UPEM: source=%s, target=%s",
                        source_upem,
                        target_upem,
                    )
                    scale_upem(instance, target_upem)
            drop_font_tables(instance, job.drop_table_tags)
            if transform_config:
                apply_source_master_transform(instance, transform_config)
                normalize_widths(instance, transform_config)
                if job.convert_cff_to_glyf and "CFF " in instance:
                    convert_cff_static_to_glyf(instance)
                recalculate_font(instance, transform_config)
            instance.save(output_path)
        finally:
            instance.close()
    finally:
        font.close()


def instantiate_masters_from_vf(
    vf_path: Path,
    output_dir: Path,
    masters: CJKMasterLocations,
    process_pool: Executor,
    output_suffix: str = ".ttf",
    drop_table_tags: Iterable[str] = (),
    target_upem: int | None = None,
    transform_config: CJKBuildConfig | None = None,
    convert_cff_to_glyf: bool = True,
) -> tuple[Path, Path, Path]:
    """Instantiate the configured static masters from a variable font."""
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.debug(
        "Instantiate CJK masters: input=%s, output_dir=%s",
        vf_path,
        output_dir,
    )
    master_entries = list(ordered_master_locations(masters))
    paths = [
        output_dir / f"{output_weight}-master{output_suffix}"
        for output_weight, _ in master_entries
    ]
    drop_tags = tuple(drop_table_tags)
    if _try_native_instantiate_masters_batch(
        vf_path,
        master_entries,
        paths,
        drop_table_tags=drop_tags,
        target_upem=target_upem,
        transform_config=transform_config,
        convert_cff_to_glyf=convert_cff_to_glyf,
    ):
        logger.debug("CJK masters ready (native batch): output_dir=%s", output_dir)
        return cast("tuple[Path, Path, Path]", tuple(paths))

    futures = [
        process_pool.submit(
            instantiate_variable_font_job,
            MasterBuildJob(
                input_path=str(vf_path),
                output_path=str(output_path),
                axes=axes,
                static=True,
                optimize=False,
                drop_table_tags=drop_tags,
                target_upem=target_upem,
                transform_config=transform_config,
                convert_cff_to_glyf=convert_cff_to_glyf,
            ),
        )
        for (_, axes), output_path in zip(master_entries, paths, strict=True)
    ]
    for future in futures:
        future.result()
    logger.debug("CJK masters ready: output_dir=%s", output_dir)
    return cast("tuple[Path, Path, Path]", tuple(paths))


def skew_and_save_italic_master_job(
    font_path: str,
    italic_angle: float,
    task: str,
) -> None:
    """Skew an already-instantiated static master file in place and update metadata."""
    set_log_task(task)
    instance = TTFont(font_path, recalcTimestamp=False)
    try:
        skew_glyphs(instance, italic_angle)
        update_italic_metadata(instance, italic_angle)
        recalculate_font_metrics(instance)
        instance.save(font_path)
    finally:
        instance.close()


def _try_native_instantiate_italic_masters_batch(
    vf_path: Path,
    master_entries: list[tuple[int, dict[str, float]]],
    paths: list[Path],
) -> bool:
    if not master_entries:
        return False
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(
        native, "instantiate_variable_font_batch_to_files"
    ):
        return False
    has_cff2, _ = _probe_source_font_path_for_native(
        vf_path,
        need_cff2=True,
        need_marks=False,
    )
    specs = [
        {
            "axes": dict(axes),
            "optimize": False,
            "make_static": True,
            "update_font_names": False,
            "downgrade_cff2": has_cff2,
            "remove_overlaps": False,
        }
        for _, axes in master_entries
    ]
    native.instantiate_variable_font_batch_to_files(
        str(vf_path),
        json.dumps(specs),
        [str(p) for p in paths],
    )
    return True


def _try_native_instantiate_italic_master_job(job: ItalicMasterJob) -> bool:
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(native, "instantiate_variable_font"):
        return False
    font_bytes = Path(job.input_path).read_bytes()
    has_cff2, _ = _probe_source_font_for_native(
        font_bytes,
        need_cff2=True,
        need_marks=False,
    )
    out_bytes = native.instantiate_variable_font(
        font_bytes,
        dict(job.axes),
        optimize=False,
        make_static=True,
        update_font_names=False,
        downgrade_cff2=has_cff2,
        remove_overlaps=False,
    )
    instance = TTFont(BytesIO(out_bytes), recalcTimestamp=False)
    try:
        skew_glyphs(instance, job.italic_angle)
        update_italic_metadata(instance, job.italic_angle)
        recalculate_font_metrics(instance)
        instance.save(job.output_path)
    finally:
        instance.close()
    return True


def instantiate_italic_master_job(job: ItalicMasterJob) -> None:
    """Top-level process-pool entrypoint: instantiate, skew and save one master."""
    input_path, output_path, axes = job.input_path, job.output_path, job.axes
    italic_angle = job.italic_angle
    set_log_task(job.task)
    if _try_native_instantiate_italic_master_job(job):
        return
    font = load_font(input_path, decompile=True)
    try:
        logger.debug("Instantiate italic font: path=%s, axes=%s", input_path, axes)
        instance = instantiate_variable_font(
            font,
            axes,
            optimize=False,
            static=True,
            downgrade_cff2="CFF2" in font,
        )
        try:
            skew_glyphs(instance, italic_angle)
            update_italic_metadata(instance, italic_angle)
            recalculate_font_metrics(instance)
            instance.save(output_path)
        finally:
            instance.close()
    finally:
        font.close()


def instantiate_italic_masters_from_vf(
    vf_path: Path,
    output_dir: Path,
    masters: CJKMasterLocations,
    process_pool: Executor,
    italic_angle: float,
    task: str = "cjk",
) -> tuple[Path, Path, Path]:
    """Instantiate and skew configured static masters from a variable font."""
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.debug(
        "Instantiate italic CJK masters: input=%s, output_dir=%s, angle=%s",
        vf_path,
        output_dir,
        italic_angle,
    )
    master_entries = list(ordered_master_locations(masters))
    paths = [
        output_dir / f"{output_weight}-italic-master.ttf"
        for output_weight, _ in master_entries
    ]
    if _try_native_instantiate_italic_masters_batch(vf_path, master_entries, paths):
        futures = [
            process_pool.submit(
                skew_and_save_italic_master_job,
                str(output_path),
                italic_angle,
                task,
            )
            for output_path in paths
        ]
        for future in futures:
            future.result()
        logger.debug(
            "Italic CJK masters ready (native batch): output_dir=%s", output_dir
        )
        return cast("tuple[Path, Path, Path]", tuple(paths))

    futures = [
        process_pool.submit(
            instantiate_italic_master_job,
            ItalicMasterJob(
                input_path=str(vf_path),
                output_path=str(output_path),
                axes=axes,
                italic_angle=italic_angle,
                task=task,
            ),
        )
        for (_, axes), output_path in zip(master_entries, paths, strict=True)
    ]
    for future in futures:
        future.result()
    logger.debug("Italic CJK masters ready: output_dir=%s", output_dir)
    return cast("tuple[Path, Path, Path]", tuple(paths))


def map_weight_coordinate(
    coordinate: float,
    source_min: float,
    source_default: float,
    source_max: float,
    target_min: float,
    target_default: float,
    target_max: float,
) -> float:
    """Map a feature-font weight coordinate onto another weight axis."""
    if coordinate <= source_default:
        if source_default == source_min:
            return target_default
        ratio = (coordinate - source_min) / (source_default - source_min)
        return target_min + ratio * (target_default - target_min)
    if source_max == source_default:
        return target_default
    ratio = (coordinate - source_default) / (source_max - source_default)
    return target_default + ratio * (target_max - target_default)


def feature_weight_instances(feature_font: TTFont) -> tuple[CJKWeightInstance, ...]:
    """Read static weight instances from the Maple feature font."""
    if "fvar" not in feature_font:
        raise ValueError("Feature font is missing fvar table")
    instances: list[CJKWeightInstance] = []
    for instance in feature_font["fvar"].instances:
        if "wght" not in instance.coordinates:
            continue
        name = feature_font["name"].getDebugName(instance.subfamilyNameID)
        if not name:
            raise ValueError(
                f"Feature font is missing instance name ID {instance.subfamilyNameID}"
            )
        instances.append(CJKWeightInstance(name, float(instance.coordinates["wght"])))
    return tuple(sorted(instances, key=lambda item: item.coordinate))


def _try_native_instantiate_static_font_job(job: StaticInstanceJob) -> bool:
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(native, "instantiate_variable_font"):
        return False
    var_font = StaticFontCache.get(job.input_path)
    has_cff2 = "CFF2" in var_font
    has_glyf = "glyf" in var_font
    font_bytes = Path(job.input_path).read_bytes()
    out_bytes = native.instantiate_variable_font(
        font_bytes,
        {"wght": job.coordinate},
        optimize=True,
        make_static=True,
        update_font_names=False,
        downgrade_cff2=has_cff2,
        remove_overlaps=has_glyf,
    )
    instance = TTFont(BytesIO(out_bytes), recalcTimestamp=False)
    try:
        finalize_static_font_instance(
            instance,
            job.output_path,
            job.name,
            job.is_italic,
            job.config,
            job.font_config,
            remove_overlaps=not has_glyf,
        )
    finally:
        instance.close()
    return True


def instantiate_static_font_job(job: StaticInstanceJob) -> None:
    """Instantiate one static CJK font and apply final naming cleanup."""
    set_log_task(job.config.locale_name.lower())
    logger.debug(
        "Instantiate CJK static font: name=%s, italic=%s",
        job.name,
        job.is_italic,
    )
    if _try_native_instantiate_static_font_job(job):
        return
    var_font = StaticFontCache.get(job.input_path)
    instance = instantiate_variable_font(
        var_font,
        {"wght": job.coordinate},
        static=True,
        downgrade_cff2="CFF2" in var_font,
    )
    try:
        finalize_static_font_instance(
            instance,
            job.output_path,
            job.name,
            job.is_italic,
            job.config,
            job.font_config,
            remove_overlaps=True,
        )
    finally:
        instance.close()
