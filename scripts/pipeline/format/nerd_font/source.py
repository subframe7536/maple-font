"""Where Nerd Font glyphs come from: a prebuilt base font or FontPatcher."""

from __future__ import annotations

import tempfile
from os import makedirs, path
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.font_ops.fonttools import TTFont, load_font
from scripts.font_ops.merge import merge_ttfonts
from scripts.font_ops.nerd_font import parse_codes_from_json
from scripts.font_ops.subset import subset_to_codepoints
from scripts.pipeline.paths import SRC, TEMP, static_base_name
from scripts.utils.downloads import check_font_patcher, github_host
from scripts.utils.errors import BuildDependencyError
from scripts.utils.process import get_font_forge_bin
from scripts.utils.process import run as run_command

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.output import Layout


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
    with tempfile.TemporaryDirectory(dir=patcher_root) as patcher_tmp:
        patcher_output_dir = Path(patcher_tmp)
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

        variant = font_config.get_nf_variant()
        generated_path = str(
            variant.patched_font_path(patcher_output_dir, font_path.name)
        )
        font = load_font(generated_path)
    if "nonmarkingreturn" in font.getGlyphNames():
        font["hmtx"]["nonmarkingreturn"] = (font_config.get_cell_width(), 0)
    return font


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
        else:
            if source_font_path is None:
                source_font_path = (
                    layout[static_base_name(font_config)]
                    / f"{font_config.family_name_compact}-Regular.ttf"
                )
            font = build_nf_by_font_patcher(
                source_font_path, font_config, output_dir=TEMP / "nf-patcher"
            )
        return subset_to_codepoints(font, parse_codes_from_json())

    return load_font(variant.base_path(SRC), decompile=True)
