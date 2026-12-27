from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.cjk.config.parsing import ordered_master_locations
from scripts.cjk.instances import (
    _build_source_master_transform_spec,
    _probe_source_font_path_for_native,
    instantiate_masters_from_vf,
)
from scripts.cjk.master_transform import apply_source_master_transform, normalize_widths
from scripts.cjk.outlines import (
    cff_master_glyph_order,
    convert_cff_master_files_to_glyf_tables_parallel,
    detect_outline_format,
    install_existing_glyf_tables,
)
from scripts.cjk.postprocess import recalculate_font
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.subset import SubsetConfig, subset_to_codepoints
from scripts.font_ops.variable import (
    drop_font_tables,
    get_cmap_codepoints,
)
from scripts.utils.downloads import resolve_cached_download
from scripts.utils.logging import logger
from scripts.utils.native import load_native_module

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.cjk.config.models import CJKBuildConfig, CJKSourceConfig


@dataclass(frozen=True)
class SourceBuildState:
    outline_format: Literal["glyf", "cff2"]
    subset_path: Path
    source_codepoints: set[int]
    keep_codepoints: set[int]
    master_paths: tuple[Path, Path, Path]


def resolve_source_font(
    source: CJKSourceConfig,
    github_mirror: str,
    *,
    required_axes: set[str] | None = None,
) -> Path:
    """Resolve the input for a build or CLI axis inspection before opening it."""
    download = source.download

    def validate(candidate: Path) -> None:
        with candidate.open("rb") as stream, TTFont(stream, lazy=True) as font:
            if "fvar" not in font:
                raise ValueError(f"Source font must be variable: {candidate}")
            available = {axis.axisTag for axis in font["fvar"].axes}
            if required_axes and not required_axes.issubset(available):
                raise ValueError(
                    f"Missing CJK source axes: {sorted(required_axes - available)}"
                )
            detect_outline_format(font, candidate)

    return resolve_cached_download(
        "CJK source font",
        source.path,
        download.url if download else None,
        github_mirror,
        path_in_archive=download.path_in_archive if download else None,
        expected_sha256=download.sha256 if download else None,
        validate=validate,
    )


def get_allowed_codepoints(source_font: TTFont, config: CJKBuildConfig) -> set[int]:
    """Select source codepoints allowed by configured ranges and encoding."""
    allowed = {
        codepoint
        for codepoint in get_cmap_codepoints(source_font)
        if any(start <= codepoint <= end for start, end in config.unicode.ranges)
    }
    if not config.unicode.filter_encoding:
        return allowed

    filtered: set[int] = set()
    for codepoint in allowed:
        try:
            chr(codepoint).encode(config.unicode.filter_encoding)
        except UnicodeEncodeError:
            continue
        filtered.add(codepoint)
    return filtered


def prepare_source_subset(
    source_path: Path,
    keep_codepoints: set[int],
    excluded_codepoints: set[int],
    config: CJKBuildConfig,
    out_path: Path,
) -> int:
    """Subset the CJK source to configured codepoints not already in the feature font."""
    font = load_font(source_path, decompile=True)
    try:
        drop_font_tables(font, config.source.drop_tables)
        filtered_codepoints = (
            keep_codepoints - excluded_codepoints
            if config.unicode.exclude_feature_codepoints
            else keep_codepoints
        )
        removed = len(keep_codepoints) - len(filtered_codepoints)
        if "gvar" in font:
            variations = font["gvar"].variations
            for glyph_name in font.getGlyphOrder():
                if glyph_name not in variations:
                    variations[glyph_name] = []
        subset_to_codepoints(
            font,
            filtered_codepoints,
            options=SubsetConfig(
                layout_features=(),
                name_ids=("*",),
                name_legacy=True,
                name_languages=("*",),
                notdef_outline=True,
                recalc_bounds=True,
                recalc_timestamp=False,
                recommended_glyphs=False,
            ),
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        font.save(out_path)
        return removed
    finally:
        font.close()


def convert_cff_master_files_to_glyf(
    input_paths: tuple[str, str, str],
    output_paths: tuple[str, str, str],
    executor: Executor,
    transform_config: CJKBuildConfig | None = None,
) -> None:
    """Convert three compatible CFF source masters to TTF together."""
    glyph_order = cff_master_glyph_order(input_paths)
    glyf_tables = convert_cff_master_files_to_glyf_tables_parallel(
        input_paths,
        glyph_order,
        executor,
    )
    fonts = [load_font(path, decompile=True) for path in input_paths]
    try:
        install_existing_glyf_tables(fonts, glyf_tables)
        for font, output_path in zip(fonts, output_paths, strict=False):
            if transform_config is not None:
                apply_source_master_transform(font, transform_config)
                normalize_widths(font, transform_config)
                recalculate_font(font, transform_config)
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            font.save(output_path)
    finally:
        for font in fonts:
            font.close()


def _try_native_instantiate_cff2_masters_to_glyf(
    subset_path: Path,
    output_paths: tuple[Path, Path, Path],
    config: CJKBuildConfig,
    target_upem: int,
) -> bool:
    native = load_native_module(allow_download=False)
    if native is None or not hasattr(native, "instantiate_cff2_masters_to_glyf_files"):
        return False
    _, mark_codepoints = _probe_source_font_path_for_native(
        subset_path,
        need_cff2=False,
        need_marks=True,
    )
    transform_json = json.dumps(
        _build_source_master_transform_spec(
            config,
            convert_cff_to_glyf=False,
            zero_width_codepoints=mark_codepoints,
        )
    )
    master_axes = [
        dict(axes) for _, axes in ordered_master_locations(config.source.masters)
    ]
    output_dir = output_paths[0].parent
    output_dir.mkdir(parents=True, exist_ok=True)
    native.instantiate_cff2_masters_to_glyf_files(
        str(subset_path),
        master_axes,
        [str(p) for p in output_paths],
        target_upem=target_upem,
        transform_json=transform_json,
    )
    return True


def prepare_source_masters(
    subset_path: Path,
    config: CJKBuildConfig,
    process_pool: Executor,
    target_upem: int,
    outline_format: Literal["glyf", "cff2"],
) -> tuple[Path, Path, Path]:
    """Instantiate transformed source masters for the variable-base pipeline."""
    logger.debug(
        "Prepare CJK source masters: subset=%s, outline=%s",
        subset_path,
        outline_format,
    )
    if outline_format != "cff2":
        paths = instantiate_masters_from_vf(
            subset_path,
            config.temp_dir / "source-masters",
            config.source.masters,
            process_pool,
            ".ttf",
            target_upem=target_upem,
            transform_config=config,
        )
        logger.debug("CJK source masters prepared: output_dir=%s", paths[0].parent)
        return paths

    ttf_master_paths = tuple(
        config.temp_dir / "source-masters" / f"{weight}-master.ttf"
        for weight, _ in ordered_master_locations(config.source.masters)
    )
    output_paths = (ttf_master_paths[0], ttf_master_paths[1], ttf_master_paths[2])
    if _try_native_instantiate_cff2_masters_to_glyf(
        subset_path,
        output_paths,
        config,
        target_upem,
    ):
        logger.debug(
            "CFF2 source masters converted to glyf via native mutator: output_dir=%s",
            output_paths[0].parent,
        )
        return output_paths

    cff_master_paths = instantiate_masters_from_vf(
        subset_path,
        config.temp_dir / "source-masters-cff",
        config.source.masters,
        process_pool,
        ".otf",
        target_upem=target_upem,
        convert_cff_to_glyf=False,
    )
    cff_master_path_strings = (
        str(cff_master_paths[0]),
        str(cff_master_paths[1]),
        str(cff_master_paths[2]),
    )
    ttf_master_path_strings = (
        str(output_paths[0]),
        str(output_paths[1]),
        str(output_paths[2]),
    )
    convert_cff_master_files_to_glyf(
        cff_master_path_strings,
        ttf_master_path_strings,
        process_pool,
        config,
    )
    logger.debug(
        "CFF2 source masters converted to glyf: output_dir=%s",
        output_paths[0].parent,
    )
    return output_paths
