"""Where Nerd Font glyphs come from: a prebuilt base font or FontPatcher."""

from __future__ import annotations

import hashlib
import json
from os import makedirs, path
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.font_ops.merge import merge_ttfonts
from scripts.font_ops.nerd_font import parse_codes_from_json
from scripts.font_ops.subset import subset_to_codepoints
from scripts.pipeline.paths import (
    CACHE,
    SRC,
    TEMP,
    read_vertical_metric,
    static_base_name,
)
from scripts.utils.downloads import check_font_patcher, github_host
from scripts.utils.errors import BuildDependencyError
from scripts.utils.files import is_fresh, staging_dir
from scripts.utils.logging import nerd_font_log
from scripts.utils.process import get_font_forge_bin
from scripts.utils.process import run as run_command

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.output import Layout

NF_BASE_CACHE = CACHE / "nf-base"


def font_forge_bin(cfg: ResolvedConfig) -> str | None:
    return cfg.nerd_font.font_forge_bin or get_font_forge_bin()


def asset_inputs(cfg: ResolvedConfig) -> list[Path]:
    """Files that change the Nerd Font glyphs added to Maple."""
    if cfg.uses_font_patcher():
        return [Path("FontPatcher")]
    return [cfg.get_nf_variant().base_path(SRC)]


def ensure_font_patcher_available(config: ResolvedConfig) -> None:
    if not config.uses_font_patcher():
        return
    forge = font_forge_bin(config)
    if not forge or not path.exists(forge):
        raise BuildDependencyError(
            f"FontForge bin ({forge}) not found, cannot build with Nerd Font Patcher"
        )
    if not check_font_patcher(
        version=config.nerd_font.version,
        github_mirror=github_host(config.github_mirror),
    ):
        raise BuildDependencyError(
            "Nerd Font Patcher assets are unavailable for the requested version"
        )


def build_nf_by_prebuild_nerd_font(
    font_path: Path,
    font_config: ResolvedConfig,
) -> TTFont:
    if font_config.get_width_name():
        raise ValueError(
            "Prebuilt Nerd Font base fonts only support the default width; "
            "use FontPatcher for non-default widths"
        )
    variant = font_config.get_nf_variant()
    return merge_ttfonts(
        base_font_path=str(font_path),
        extra_font_path=str(variant.base_path(SRC)),
    )


def build_nf_by_font_patcher(
    font_path: Path,
    font_config: ResolvedConfig,
    output_dir: str | Path | None = None,
) -> TTFont:
    """Patch a base font with FontPatcher and return the generated font."""
    forge = font_forge_bin(font_config)
    if forge is None:
        raise BuildDependencyError(
            "FontForge bin is unavailable after dependency validation"
        )
    patcher_root = Path(output_dir or TEMP / "nf-patcher")
    makedirs(patcher_root, exist_ok=True)
    with staging_dir(patcher_root / font_path.stem) as patcher_output_dir:
        patcher_args = [
            forge,
            "FontPatcher/font-patcher",
            "-l",
            "--careful",
            "--outputdir",
            str(patcher_output_dir),
            *font_config.nerd_font.glyphs,
        ]
        if font_config.nerd_font.propo:
            patcher_args.append("--variable-width-glyphs")
        elif font_config.nerd_font.mono:
            patcher_args.append("--mono")
        patcher_args.extend(font_config.nerd_font.extra_args)
        patcher_args.append(str(font_path))
        run_command(patcher_args)

        # FontPatcher names its output from the name table (e.g. it drops width
        # words and appends the subfamily), so it cannot be predicted from the
        # input file name. Each job has a private directory with a single output.
        generated = sorted(patcher_output_dir.glob("*.ttf"))
        if len(generated) != 1:
            raise BuildDependencyError(
                f"FontPatcher should generate exactly one TTF for {font_path.name}, "
                f"found {[p.name for p in generated]}"
            )
        font = load_font(str(generated[0]))
    if "nonmarkingreturn" in font.getGlyphNames():
        font["hmtx"]["nonmarkingreturn"] = (font_config.get_cell_width(), 0)
    return font


def cached_nf_base_path(font_config: ResolvedConfig) -> Path:
    """Return the cache path for a FontPatcher-generated NF base font."""
    variant = font_config.get_nf_variant()
    cell_width = font_config.get_cell_width()
    suffix = f"-{variant.suffix}" if variant.suffix else ""
    payload = {
        "suffix": variant.suffix,
        "cell_width": cell_width,
        "vertical_metric": list(read_vertical_metric()),
        "version": font_config.nerd_font.version,
        "glyphs": list(font_config.nerd_font.glyphs),
        "mono": font_config.nerd_font.mono,
        "propo": font_config.nerd_font.propo,
        "extra_args": list(font_config.nerd_font.extra_args),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
    return NF_BASE_CACHE / f"MapleMono-NF-Base{suffix}-w{cell_width}-{digest}.ttf"


def ensure_cached_nf_base(
    source_font_path: Path,
    font_config: ResolvedConfig,
) -> Path:
    """Build (once) and cache a subsetted FontPatcher NF base for this config."""
    cache_path = cached_nf_base_path(font_config)
    patcher_dir = Path("FontPatcher")
    if cache_path.is_file() and (
        not patcher_dir.exists() or is_fresh([cache_path], [patcher_dir])
    ):
        nerd_font_log.info("Reuse cached Nerd Font base: %s", cache_path)
        return cache_path

    font = build_nf_by_font_patcher(
        source_font_path, font_config, output_dir=TEMP / "nf-patcher"
    )
    try:
        subset_to_codepoints(font, parse_codes_from_json())
        save_font_atomic(font, cache_path)
    finally:
        font.close()
    nerd_font_log.info("Cached Nerd Font base: %s", cache_path)
    return cache_path


def nerd_font_variable_source_path(font_config: ResolvedConfig) -> Path | None:
    """Return the prebuilt static Nerd Font path when FontPatcher is not used."""
    if font_config.uses_font_patcher():
        return None
    return font_config.get_nf_variant().base_path(SRC)


def load_nerd_font_variable_source(
    font_config: ResolvedConfig,
    layout: Layout,
    source_font_path: Path | None = None,
) -> TTFont:
    """Load the static glyph source used to add Nerd Font glyphs to a VF."""
    variant = font_config.get_nf_variant()
    if font_config.uses_font_patcher():
        cache_path = cached_nf_base_path(font_config)
        if cache_path.is_file() and is_fresh([cache_path], [Path("FontPatcher")]):
            return load_font(cache_path, decompile=True)
        # A static NF font built earlier in this run already is the patched Regular.
        patched_path = (
            variant.patched_style_path(layout["nf"], font_config.family_name_compact)
            if "nf" in layout
            else None
        )
        if (
            source_font_path is None
            and patched_path is not None
            and patched_path.is_file()
        ):
            font = load_font(patched_path, decompile=True)
            return subset_to_codepoints(font, parse_codes_from_json())
        if source_font_path is None:
            source_font_path = (
                layout[static_base_name(font_config)]
                / f"{font_config.family_name_compact}-Regular.ttf"
            )
        base_path = ensure_cached_nf_base(source_font_path, font_config)
        return load_font(base_path, decompile=True)

    return load_font(variant.base_path(SRC), decompile=True)
