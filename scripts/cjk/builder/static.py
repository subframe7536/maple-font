from __future__ import annotations

from os import makedirs
from typing import TYPE_CHECKING

from scripts.cjk.assets import static_base_dir
from scripts.cjk.config import CJKBuildConfig, CJKWeightInstance
from scripts.cjk.instances import (
    StaticInstanceJob,
    feature_weight_instances,
    instantiate_static_font_job,
    map_weight_coordinate,
)
from scripts.cjk.postprocess import load_feature_variable_font
from scripts.cjk.variable import (
    weight_axis,
)
from scripts.font_ops.fonttools import load_font
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Collection
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.font_ops.names import FontNameConfig


def build_static_fonts(
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    executor: Executor,
    required_styles: Collection[str] | None = None,
) -> Path:
    """Map feature weights onto both variable bases and instantiate selected styles."""
    static_dir = static_base_dir(config)
    var_font_names = (config.output.regular_variable, config.output.italic_variable)
    makedirs(static_dir, exist_ok=True)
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
            var_font = load_font(input_path, decompile=True)
            try:
                var_axis = weight_axis(var_font)
                if var_axis is None:
                    raise ValueError(
                        "Both variable and feature fonts must contain wght axis"
                    )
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

            for instance in mapped_instances:
                style_name = f"{instance.name}{'Italic' if is_italic else ''}"
                style_name = style_name.replace("RegularItalic", "Italic")
                if required_styles is not None and style_name not in required_styles:
                    continue
                output_name = f"{config.naming.static_file_prefix}-{style_name}.ttf"
                job = StaticInstanceJob(
                    input_path=str(input_path),
                    output_path=str(static_dir / output_name),
                    coordinate=instance.coordinate,
                    name=instance.name,
                    is_italic=is_italic,
                    config=config,
                    font_config=font_config,
                )
                futures.append(
                    executor.submit(
                        instantiate_static_font_job,
                        job,
                    )
                )
    finally:
        feature_font.close()

    for future in futures:
        future.result()
    if required_styles is not None:
        static_prefix = f"{config.naming.static_file_prefix}-"
        for static_path in static_dir.glob(f"{static_prefix}*.ttf"):
            style_name = static_path.stem.removeprefix(static_prefix)
            if style_name not in required_styles:
                static_path.unlink()
    logger.debug("CJK static fonts ready: output_dir=%s", static_dir)
    return static_dir
