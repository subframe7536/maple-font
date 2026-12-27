from __future__ import annotations

import json
from concurrent.futures import wait
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from scripts.cjk.assets import install_files, static_base_dir
from scripts.cjk.config.models import CJKBuildConfig, CJKWeightInstance
from scripts.cjk.instances import (
    StaticInstanceJob,
    feature_weight_instances,
    instantiate_static_font_job,
    map_weight_coordinate,
)
from scripts.cjk.postprocess import (
    finalize_static_font_instance,
    load_feature_variable_font,
)
from scripts.font_ops.fonttools import TTFont
from scripts.font_ops.variable import (
    weight_axis,
)
from scripts.utils.logging import logger
from scripts.utils.native import load_native_module

if TYPE_CHECKING:
    from collections.abc import Collection
    from concurrent.futures import Executor

    from scripts.font_ops.names import FontNameConfig


def finalize_static_font_file_job(
    job: StaticInstanceJob,
    *,
    remove_overlaps: bool,
) -> None:
    """Open an instantiated static font file, apply naming/metadata cleanup, and save."""
    instance = TTFont(job.output_path, recalcTimestamp=False)
    try:
        finalize_static_font_instance(
            instance,
            job.output_path,
            job.name,
            job.is_italic,
            job.config,
            job.font_config,
            remove_overlaps=remove_overlaps,
        )
    finally:
        instance.close()


def _run_native_static_batch(
    input_path: Path,
    jobs: list[StaticInstanceJob],
    *,
    has_cff2: bool,
    has_glyf: bool,
    executor: Executor | None = None,
) -> bool:
    """Instantiate all styles for one variable font in parallel via rayon."""
    if not jobs:
        return True
    native = load_native_module(allow_download=False)
    if native is None:
        return False
    specs = [
        {
            "axes": {"wght": job.coordinate},
            "optimize": True,
            "make_static": True,
            "update_font_names": False,
            "downgrade_cff2": has_cff2,
            "remove_overlaps": has_glyf,
        }
        for job in jobs
    ]
    specs_json = json.dumps(specs)
    if hasattr(native, "instantiate_variable_font_batch_to_files"):
        native.instantiate_variable_font_batch_to_files(
            str(input_path),
            specs_json,
            [job.output_path for job in jobs],
        )
        if executor is not None and len(jobs) > 1:
            futures = [
                executor.submit(
                    finalize_static_font_file_job,
                    job,
                    remove_overlaps=not has_glyf,
                )
                for job in jobs
            ]
            wait(futures)
            for future in futures:
                future.result()
        else:
            for job in jobs:
                finalize_static_font_file_job(job, remove_overlaps=not has_glyf)
        return True
    if not hasattr(native, "instantiate_variable_font_batch"):
        return False
    font_bytes = input_path.read_bytes()
    outputs = native.instantiate_variable_font_batch(font_bytes, specs_json)
    for job, out_bytes in zip(jobs, outputs, strict=True):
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


def build_static_fonts(
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    executor: Executor,
    required_styles: Collection[str] | None = None,
) -> Path:
    """Map feature weights onto both variable bases and instantiate selected styles."""
    static_dir = static_base_dir(config)
    var_font_names = (config.output.regular_variable, config.output.italic_variable)
    static_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=static_dir.parent) as tmp:
        staged = Path(tmp)
        _generate_instances(
            config, font_config, executor, required_styles, staged, var_font_names
        )
        targets = [static_dir / p.name for p in sorted(staged.glob("*.ttf"))]
        if required_styles is not None:
            targets = [
                static_dir / f"{config.naming.static_file_prefix}-{style}.ttf"
                for style in sorted(set(required_styles))
            ]
        install_files(staged, targets)
        if required_styles is None and static_dir.exists():
            expected_names = {target.name for target in targets}
            for existing in static_dir.glob("*.ttf"):
                if existing.name not in expected_names:
                    existing.unlink()
    return static_dir


def _generate_instances(
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    executor: Executor,
    required_styles: Collection[str] | None,
    static_dir: Path,
    var_font_names: tuple[str, str],
) -> None:
    futures = []
    feature_font = load_feature_variable_font(config.feature_font_path)
    try:
        feature_axis = weight_axis(feature_font)
        if feature_axis is None:
            raise ValueError("Feature font is missing wght axis")
        feature_instances = feature_weight_instances(feature_font)
        logger.debug(
            "Generate CJK static fonts: variable_fonts=%s, instances=%s, output_dir=%s",
            len(var_font_names),
            len(var_font_names) * len(feature_instances),
            static_dir,
        )
        for font_name in var_font_names:
            is_italic = "Italic" in font_name
            input_path = config.output.dir / font_name
            var_font = TTFont(input_path, lazy=True)
            try:
                var_axis = weight_axis(var_font)
                if var_axis is None:
                    raise ValueError(
                        "Both variable and feature fonts must contain wght axis"
                    )
                has_cff2 = "CFF2" in var_font
                has_glyf = "glyf" in var_font
                mapped_instances = tuple(
                    CJKWeightInstance(
                        instance.name,
                        map_weight_coordinate(
                            instance.coordinate,
                            float(feature_axis.minValue),
                            float(feature_axis.defaultValue),
                            float(feature_axis.maxValue),
                            float(var_axis.minValue),
                            float(var_axis.defaultValue),
                            float(var_axis.maxValue),
                        ),
                    )
                    for instance in feature_instances
                )
            finally:
                var_font.close()

            vf_jobs: list[StaticInstanceJob] = []
            for instance in mapped_instances:
                style_name = f"{instance.name}{'Italic' if is_italic else ''}"
                style_name = style_name.replace("RegularItalic", "Italic")
                if required_styles is not None and style_name not in required_styles:
                    continue
                output_name = f"{config.naming.static_file_prefix}-{style_name}.ttf"
                vf_jobs.append(
                    StaticInstanceJob(
                        input_path=str(input_path),
                        output_path=str(static_dir / output_name),
                        coordinate=instance.coordinate,
                        name=instance.name,
                        is_italic=is_italic,
                        config=config,
                        font_config=font_config,
                    )
                )

            if _run_native_static_batch(
                input_path,
                vf_jobs,
                has_cff2=has_cff2,
                has_glyf=has_glyf,
                executor=executor,
            ):
                continue

            futures.extend(
                executor.submit(instantiate_static_font_job, job) for job in vf_jobs
            )
    finally:
        feature_font.close()
        wait(futures)

    for future in futures:
        future.result()
