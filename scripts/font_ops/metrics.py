from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.font_ops.fonttools import load_font
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from scripts.font_ops.fonttools import TTFont


def read_font_vertical_metric(font_path: str | Path) -> tuple[int, int]:
    font = load_font(font_path)
    try:
        return (font["hhea"].ascender, font["hhea"].descender)
    finally:
        font.close()


def verify_glyph_width(
    font: TTFont,
    expect_widths: Sequence[int] | None,
    file_name: str | None = None,
    custom_widths: Mapping[str, int] | None = None,
) -> None:
    if expect_widths is None and not custom_widths:
        return

    metrics = font["hmtx"].metrics
    glyph_names = (
        font.getGlyphNames()
        if expect_widths is not None
        else [name for name in (custom_widths or {}) if name in metrics]
    )
    unexpected: list[tuple[str, int, Sequence[int]]] = []
    for name in glyph_names:
        width, _ = metrics[name]
        custom_width = custom_widths.get(name) if custom_widths else None
        allowed: Sequence[int] = (
            (custom_width,) if custom_width is not None else expect_widths or ()
        )
        if width not in allowed:
            unexpected.append((name, width, allowed))

    if not unexpected:
        logger.debug("Verified glyph widths: file=%s", file_name)
        return

    if not custom_widths:
        unexpected_glyphs = "\n".join(
            f"{name}  =>  {width}" for name, width, _ in unexpected
        )
        raise Exception(
            f"{file_name or 'The font'} may contains glyphs that width is not in {list(expect_widths or ())}, which may broke monospace rule.\n{unexpected_glyphs}"
        )
    unexpected_glyphs = "\n".join(
        f"{name}  =>  {width} (expected one of {list(allowed)})"
        for name, width, allowed in unexpected
    )
    raise Exception(
        f"{file_name or 'The font'} contains glyphs with unexpected advance widths.\n"
        f"{unexpected_glyphs}"
    )


def adjust_line_height(
    font: TTFont, factor: float, metric: tuple[float, float]
) -> None:
    if "hhea" not in font:
        raise ValueError("No hhea table found.")
    if "OS/2" not in font:
        raise ValueError("No OS/2 table found.")

    new_ascender, new_descender = calculate_line_height_metrics(factor, metric)

    logger.debug(
        "Update vertical metrics: ascender=%s, descender=%s",
        new_ascender,
        new_descender,
    )
    font.table("head").yMax = new_ascender
    font.table("head").yMin = new_descender
    font.table("hhea").ascent = new_ascender
    font.table("hhea").descent = new_descender
    os2 = font.table("OS/2")
    os2.sTypoAscender = new_ascender
    os2.sTypoDescender = new_descender
    os2.usWinAscent = new_ascender
    os2.usWinDescent = -new_descender


def calculate_line_height_metrics(
    factor: float,
    metric: tuple[float, float],
) -> tuple[int, int]:
    ascender, descender = metric
    total_height = ascender - descender
    ascender_ratio = ascender / total_height
    target_total_height = round(factor * total_height)
    target_ascender = round(target_total_height * ascender_ratio)
    return target_ascender, target_ascender - target_total_height
