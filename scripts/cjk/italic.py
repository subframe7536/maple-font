from __future__ import annotations

import math
from typing import TYPE_CHECKING

from fontTools.varLib.instancer import otRound

from scripts.cjk.variable import (
    drop_font_tables,
    rebuild_weight_masters_with_regular_default,
    recalculate_font_metrics,
)
from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.metadata import BOLD_BIT, sync_ribbi_style_metadata
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path


def update_italic_metadata(
    font: TTFont,
    italic_angle_deg: float,
    *,
    is_bold: bool | None = None,
) -> None:
    """Update font metadata for italic style."""
    if "post" in font:
        font.table("post").italicAngle = -italic_angle_deg
    effective_bold = (
        bool(font.table("OS/2").fsSelection & (1 << BOLD_BIT))
        if is_bold is None and "OS/2" in font
        else bool(is_bold)
    )
    sync_ribbi_style_metadata(
        font,
        is_bold=effective_bold,
        is_italic=True,
        clear_oblique=False,
    )
    if "hhea" in font:
        hhea = font.table("hhea")
        rise = font.table("head").unitsPerEm if "head" in font else 1000
        hhea.caretSlopeRise = rise
        hhea.caretSlopeRun = otRound(math.tan(math.radians(italic_angle_deg)) * rise)


def skew_glyphs(font: TTFont, italic_angle_deg: float) -> None:
    """Apply skew transformation to all glyphs."""
    skew_factor = math.tan(math.radians(italic_angle_deg))
    glyf_table = font["glyf"]
    hmtx = font["hmtx"]
    original_metrics = dict(hmtx.metrics)
    composite_glyphs: list[str] = []

    for glyph_name in font.getGlyphOrder():
        glyph = glyf_table[glyph_name]
        advance_width, _ = original_metrics.get(glyph_name, (0, 0))
        if getattr(glyph, "numberOfContours", 0) == 0:
            continue
        if glyph.isComposite():
            # Referenced simple glyphs are already skewed and centered in place,
            # so only skew XY component offsets to avoid double-skewing outlines.
            for component in glyph.components:
                flags = getattr(component, "flags", 0)
                if (
                    (flags & 0x0002)
                    and hasattr(component, "x")
                    and hasattr(component, "y")
                ):
                    comp_advance, _ = original_metrics.get(
                        component.glyphName, (advance_width, 0)
                    )
                    component.x = otRound(
                        component.x
                        + skew_factor * component.y
                        - skew_factor * (advance_width - comp_advance) / 2
                    )
            composite_glyphs.append(glyph_name)
            continue
        if not hasattr(glyph, "coordinates") or glyph.coordinates is None:
            coordinates, _, _ = glyph.getCoordinates(glyf_table)
            glyph.coordinates = coordinates
        glyph.coordinates.transform(((1, 0), (skew_factor, 1)))
        glyph.coordinates.translate((-otRound(skew_factor * advance_width / 2), 0))
        glyph.coordinates.toInt()
        glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax = (
            glyph.coordinates.calcIntBounds()
        )
        hmtx[glyph_name] = (advance_width, glyph.xMin)

    for glyph_name in composite_glyphs:
        glyph = glyf_table[glyph_name]
        glyph.recalcBounds(glyf_table)
        advance_width, _ = original_metrics.get(glyph_name, (0, 0))
        hmtx[glyph_name] = (advance_width, glyph.xMin)


def make_italic_master_file(
    input_path: str,
    output_path: str,
    italic_angle_deg: float,
    drop_table_tags: tuple[str, ...] = (),
) -> None:
    """Load a prepared static master, skew it, and save an italic copy."""
    font = load_font(input_path, decompile=True)
    try:
        if drop_table_tags:
            drop_font_tables(font, drop_table_tags)
        skew_glyphs(font, italic_angle_deg)
        update_italic_metadata(font, italic_angle_deg)
        recalculate_font_metrics(font)
        font.save(output_path)
    finally:
        font.close()


def generated_italic_master_paths(temp_root: Path) -> tuple[Path, Path, Path]:
    """Return stable paths for generated italic masters."""
    italic_master_dir = temp_root / "italic-masters"
    italic_master_dir.mkdir(parents=True, exist_ok=True)
    return (
        italic_master_dir / "italic-min-master.ttf",
        italic_master_dir / "italic-regular-master.ttf",
        italic_master_dir / "italic-max-master.ttf",
    )


def make_italic_master_files(
    source_paths: tuple[Path, Path, Path],
    output_paths: tuple[Path, Path, Path],
    italic_angle_deg: float,
    process_pool: Executor,
    drop_table_tags: tuple[str, ...] = (),
) -> None:
    """Build italic copies of the configured static masters in parallel."""
    futures = [
        process_pool.submit(
            make_italic_master_file,
            str(source_path),
            str(output_path),
            italic_angle_deg,
            drop_table_tags,
        )
        for source_path, output_path in zip(source_paths, output_paths, strict=False)
    ]
    for future in futures:
        future.result()


def make_italic_variable_font(
    font: TTFont,
    italic_angle_deg: float,
    temp_root: Path,
    process_pool: Executor,
    master_paths: tuple[Path, Path, Path],
    drop_table_tags: tuple[str, ...] = (),
    masters_are_italic: bool = False,
) -> TTFont:
    """Convert a loaded variable font into an italic variable font in place."""
    skew_factor = math.tan(math.radians(italic_angle_deg))
    logger.debug(
        "Build italic CJK masters: angle=%g, skew_factor=%.6f, glyphs=%s",
        italic_angle_deg,
        skew_factor,
        len(font.getGlyphOrder()),
    )

    if masters_are_italic:
        italic_master_paths = master_paths
    else:
        italic_master_paths = generated_italic_master_paths(temp_root)
        make_italic_master_files(
            master_paths,
            italic_master_paths,
            italic_angle_deg,
            process_pool,
            drop_table_tags,
        )

    rebuild_weight_masters_from_paths(font, italic_master_paths)

    update_italic_metadata(font, italic_angle_deg)
    recalculate_font_metrics(font)
    return font


def rebuild_weight_masters_from_paths(
    font: TTFont,
    master_paths: tuple[Path, Path, Path],
) -> None:
    """Replace a variable font's weight masters from static master files."""
    masters: list[TTFont] = []
    try:
        masters.extend(
            load_font(master_path, decompile=True) for master_path in master_paths
        )
        rebuild_weight_masters_with_regular_default(
            font, masters[0], masters[1], masters[2]
        )
    finally:
        for master in masters:
            master.close()
