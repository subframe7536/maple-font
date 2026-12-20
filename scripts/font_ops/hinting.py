from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ttfautohint import StemWidthMode, ttfautohint

from scripts.font_ops.fonttools import load_font
from scripts.utils.process import run_process_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.font_ops.fonttools import TTFont


@dataclass(frozen=True)
class AutoHintJob:
    input_path: str
    params: dict[str, Any]


def get_ttfautohint_options(params: dict[str, Any]) -> dict[str, Any]:
    """Translate build configuration into ttfautohint-py options."""
    options = dict(params)
    stem_width_modes = options.pop("stem_width_mode", None)
    if not stem_width_modes:
        return options

    mode_options = {
        "gray": "gray_stem_width_mode",
        "gdi_cleartype": "gdi_cleartype_stem_width_mode",
        "dw_cleartype": "dw_cleartype_stem_width_mode",
    }
    for source_key, target_key in mode_options.items():
        mode = stem_width_modes.get(source_key)
        if mode is not None:
            options[target_key] = _stem_width_mode(mode)
    return options


def has_ttfautohint_composite_bookkeeping(font: TTFont) -> bool:
    """Return True if font contains ttfautohint's composite-hinting helper glyph.

    Short-circuits when no TrueType hint program table exists. Matches both the
    `.ttfautohint` glyph name (post format 2.0) and the 1-point dummy glyph with
    ttfautohint's subglyph-flag bytecode (survives post format 3.0).
    """
    if "glyf" not in font or "fpgm" not in font:
        return False
    glyf: Any = font["glyf"]
    if ".ttfautohint" in glyf:
        return True
    for glyph_name in glyf.glyphs:
        glyph = glyf[glyph_name]
        if glyph.numberOfContours != 1:
            continue
        program = getattr(glyph, "program", None)
        if program is None:
            continue
        bytecode = program.getBytecode()
        if (
            len(bytecode) == 7
            and bytecode[0] == 0xB2
            and bytecode[2] == 0x64
            and bytecode[1] == bytecode[3]
            and bytecode[4:] == b"\x45\x60\x44"
            and len(glyph.coordinates) == 1
            and tuple(glyph.coordinates[0]) == (0, 0)
        ):
            return True
    return False


def autohint_static_fonts(
    input_path: str | Path | list[Path],
    params: dict[str, Any],
    *,
    pool_size: int = 1,
    executor: Executor | None = None,
) -> None:
    """Hint exactly the listed outputs, a single file or a flat directory."""
    if isinstance(input_path, list):
        font_paths = input_path
    else:
        path = Path(input_path)
        font_paths = [path] if path.is_file() else sorted(path.glob("*.ttf"))
    if not font_paths:
        raise FileNotFoundError(f"No TrueType fonts found in {input_path}")
    jobs = [AutoHintJob(str(font_path), dict(params)) for font_path in font_paths]
    run_process_jobs(pool_size, autohint_static_font_job, jobs, executor)


def autohint_static_font_job(job: AutoHintJob) -> None:
    """Top-level process-pool entrypoint for atomic in-place static font hinting."""
    target_path = Path(job.input_path)
    temp_path = target_path.with_name(f".{target_path.name}.autohint.tmp")
    options: dict[str, Any] = {
        "out_file": str(temp_path),
        "no_info": True,
    }
    options.update(get_ttfautohint_options(job.params))
    font = load_font(job.input_path)
    try:
        if "glyf" not in font:
            raise ValueError(f"Autohinting requires a TrueType font: {job.input_path}")
        if not options.get("dehint") and has_ttfautohint_composite_bookkeeping(font):
            raise ValueError(
                "Cannot re-hint a font that already contains ttfautohint composite "
                f"bookkeeping (.ttfautohint): {job.input_path}. Use an unhinted base "
                "font (--no-hinted) with --cjk-hinted, or disable "
                "ttfautohint_param.hint_composites."
            )
        buffer = BytesIO()
        font.save(buffer, reorderTables=None)
    finally:
        font.close()

    options["in_buffer"] = buffer.getvalue()
    try:
        ttfautohint(**options)
        temp_path.replace(target_path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def _stem_width_mode(mode: str) -> StemWidthMode:
    modes = {
        "natural": StemWidthMode.NATURAL,
        "strong": StemWidthMode.STRONG,
        "quantized": StemWidthMode.QUANTIZED,
    }
    try:
        return modes[mode]
    except KeyError as error:
        raise ValueError(f"Unknown stem width mode: {mode}") from error
