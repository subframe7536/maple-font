"""Argument parsing helpers for the Maple build pipeline."""

from __future__ import annotations

import argparse

from scripts.config.normalize import (
    WIDTH_MAP,
    BuildFormatId,
    normalize_build_formats,
    parse_scale_factor,
)
from scripts.utils.version import project_version


def _build_formats(value: str) -> list[BuildFormatId]:
    try:
        return normalize_build_formats(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _scale_factor(value: str) -> tuple[float, float]:
    try:
        return parse_scale_factor(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"invalid scale factor {value!r}; use <factor> or <width_factor>,<height_factor>"
        ) from error


def _add_toggle(
    group: argparse._ArgumentGroup,
    name: str,
    help_on: str,
    help_off: str,
) -> None:
    """Add ``--name`` / ``--no-name``, mutually exclusive, ``None`` when neither is given."""
    toggle = group.add_mutually_exclusive_group()
    dest = name.replace("-", "_")
    toggle.add_argument(
        f"--{name}", dest=dest, default=None, action="store_true", help=help_on
    )
    toggle.add_argument(
        f"--no-{name}", dest=dest, default=None, action="store_false", help=help_off
    )


def _add_general_arguments(
    parser: argparse.ArgumentParser, version: str | None
) -> None:
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"Maple Mono Builder {version or f'v{project_version()}'}",
    )
    parser.add_argument(
        "-d",
        "--dry",
        dest="dry",
        action="store_true",
        help="Output config and exit",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Use a fast debug build: add `Debug`, enable debug logging, build Regular/Italic only, and skip OTF/WOFF2/Nerd Font outputs (even with `--nf`; `--format otf` or `woff2` alone is an error)",
    )


def _add_feature_arguments(parser: argparse.ArgumentParser) -> None:
    feature_group = parser.add_argument_group("Feature Options")
    feature_group.add_argument(
        "-n",
        "--normal",
        dest="normal",
        action="store_true",
        help="Use normal preset, just like `JetBrains Mono` with slashed zero",
    )
    _add_toggle(
        feature_group,
        "standard-zero",
        "Use standard zero semantics: default dotted zero and slashed zero when `zero` is enabled",
        "Do not use standard zero semantics (default)",
    )
    _add_toggle(
        feature_group,
        "legacy-thin-weight-class",
        "Use legacy weight class values (250/275 instead of 100/200) for Thin and ExtraLight static fonts to work around GDI fake-bold in JetBrains IDEs on Windows",
        "Do not use legacy weight class values (default)",
    )
    feature_group.add_argument(
        "--feat",
        type=lambda x: x.strip().split(","),
        help="Enable and freeze the listed features, split by `,` (e.g. `--feat zero,cv01,ss07,ss08`); names are lowercase feature tags; contextual rules are enabled through `calt`",
    )
    feature_group.add_argument(
        "--disable-feat",
        type=lambda x: x.strip().split(","),
        help="Disable the listed features, split by `,` (e.g. `--disable-feat cv01,cv35`); overrides `--normal`, `--feat`, and `config.json`",
    )
    feature_group.add_argument(
        "--apply-fea-file",
        default=None,
        action="store_true",
        help="Apply matching `sources/features/{regular,italic}{_cn,}.fea` to static and variable fonts; the files are used as they are, so `--remove-tag-liga`, `--no-infinite-arrow` and the Italic calt removal of `--normal` have no effect",
    )
    hint_group = feature_group.add_mutually_exclusive_group()
    hint_group.add_argument(
        "--hinted",
        dest="hinted",
        default=None,
        action="store_true",
        help="Use hinted font as base font in NF / CJK / NF-CJK (default)",
    )
    hint_group.add_argument(
        "--no-hinted",
        dest="hinted",
        default=None,
        action="store_false",
        help="Use unhinted font as base font in NF / CJK / NF-CJK",
    )
    liga_group = feature_group.add_mutually_exclusive_group()
    liga_group.add_argument(
        "--liga",
        dest="liga",
        default=None,
        action="store_true",
        help="Preserve all the ligatures (default)",
    )
    liga_group.add_argument(
        "--no-liga",
        dest="liga",
        default=None,
        action="store_false",
        help="Remove all the ligatures",
    )
    infinite_arrow_group = feature_group.add_mutually_exclusive_group()
    infinite_arrow_group.add_argument(
        "--infinite-arrow",
        default=None,
        action="store_true",
        dest="infinite_arrow",
        help="Add infinite arrow ligature support (default)",
    )
    infinite_arrow_group.add_argument(
        "--no-infinite-arrow",
        default=None,
        action="store_false",
        dest="infinite_arrow",
        help="Do not add infinite arrow ligature support",
    )
    _add_toggle(
        feature_group,
        "remove-tag-liga",
        "Remove plain text tag ligatures like `[TODO]`",
        "Keep plain text tag ligatures like `[TODO]` (default)",
    )
    feature_group.add_argument(
        "--line-height",
        type=float,
        help="Scale factor for line height (e.g., 1.1)",
    )
    feature_group.add_argument(
        "--width",
        type=str,
        choices=WIDTH_MAP.keys(),
        default=None,
        help="Set glyph width: default (600), narrow (550), slim (500)",
    )


def _add_build_arguments(parser: argparse.ArgumentParser) -> None:
    build_group = parser.add_argument_group("Build Options")
    build_group.add_argument(
        "--format",
        dest="formats",
        type=_build_formats,
        help="Select requested output formats as a comma-separated list: variable,ttf,ttf-autohint,otf,woff2",
    )
    build_group.add_argument(
        "--ttf-only",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    build_group.add_argument(
        "--least-styles",
        action="store_true",
        help="Only build Regular / Bold / Italic / BoldItalic style",
    )
    build_group.add_argument(
        "--no-cache",
        action="store_false",
        dest="cache",
        default=True,
        help="Disable build cache and rebuild all requested outputs",
    )
    build_group.add_argument(
        "--archive",
        action="store_true",
        help="Archive each existing non-JSON output directory with config and license",
    )
    build_group.add_argument(
        "--googlefonts",
        action="store_true",
        help="Build the fixed Google Fonts recipe; ignore config.json and reject font customization options",
    )
    build_group.add_argument(
        "--qa",
        action="store_true",
        help="Run Fontspector Google Fonts QA on the built variable fonts and write fonts/report.md",
    )


def _add_nerd_font_arguments(parser: argparse.ArgumentParser) -> None:
    nerd_font_group = parser.add_argument_group("Nerd Font Options")
    nerd_font_enable_group = nerd_font_group.add_mutually_exclusive_group()
    nerd_font_enable_group.add_argument(
        "--nf",
        "--nerd-font",
        dest="nerd_font",
        default=None,
        action="store_true",
        help="Build Nerd-Font version",
    )
    nerd_font_enable_group.add_argument(
        "--no-nf",
        "--no-nerd-font",
        dest="nerd_font",
        default=None,
        action="store_false",
        help="Do not build the Nerd-Font version (default)",
    )
    _add_toggle(
        nerd_font_group,
        "nf-mono",
        "Make Nerd Font icons' width fixed",
        "Do not make Nerd Font icons' width fixed",
    )
    _add_toggle(
        nerd_font_group,
        "nf-propo",
        "Make Nerd Font icons' width variable, override `--nf-mono`",
        "Do not make Nerd Font icons' width variable",
    )
    _add_toggle(
        nerd_font_group,
        "nf-variable",
        "Build Nerd Font as a variable font",
        "Build Nerd Font as static fonts (default)",
    )
    _add_toggle(
        nerd_font_group,
        "font-patcher",
        "Force the use of Nerd Font Patcher to build NF format",
        "Do not force the use of Nerd Font Patcher (default)",
    )


def _add_cjk_arguments(parser: argparse.ArgumentParser) -> None:
    cjk_group = parser.add_argument_group("CJK Options")
    cjk_group.add_argument(
        "--cjk",
        action="append",
        help="Build Maple Mono + CJK extended fonts for locales: cn, jp, tc, kr. Repeat or use comma-separated values.",
    )
    _add_toggle(
        cjk_group,
        "cjk-variable",
        "Persist CJK-extended output as merged variable fonts.",
        "Persist CJK-extended output as static fonts (default).",
    )
    _add_toggle(
        cjk_group,
        "cjk-narrow",
        "Apply narrow CJK spacing to the selected locales.",
        "Do not apply narrow CJK spacing (default).",
    )
    cjk_group.add_argument(
        "--cjk-lang",
        type=str,
        default=None,
        help="Override OpenType meta table slng/dlng tags for selected CJK locales.",
    )
    cjk_group.add_argument(
        "--cjk-scale-factor",
        type=_scale_factor,
        help="Scale factor for selected CJK locales. Format: <factor> or <width_factor>,<height_factor>.",
    )
    cjk_group.add_argument(
        "--cjk-scale-punctuation-factor",
        type=_scale_factor,
        help="Scale factor for fullwidth punctuation glyphs in selected CJK locales. Format: <factor> or <width_factor>,<height_factor>.",
    )
    cjk_group.add_argument(
        "--cjk-both",
        action="store_true",
        help="When Nerd Font is enabled, build both NF CJK and non-NF CJK outputs.",
    )
    cjk_hint_group = cjk_group.add_mutually_exclusive_group()
    cjk_hint_group.add_argument(
        "--cjk-hinted",
        dest="cjk_hinted",
        default=None,
        action="store_true",
        help="Auto-hint final static CJK fonts.",
    )
    cjk_hint_group.add_argument(
        "--no-cjk-hinted",
        dest="cjk_hinted",
        default=None,
        action="store_false",
        help="Do not auto-hint final static CJK fonts (default).",
    )


def _add_deprecated_cn_arguments(parser: argparse.ArgumentParser) -> None:
    deprecated_cn_group = parser.add_argument_group("Deprecated CN Options")
    cn_group = deprecated_cn_group.add_mutually_exclusive_group()
    cn_group.add_argument(
        "--cn",
        dest="cn",
        default=None,
        action="store_true",
        help="Deprecated alias for `--cjk cn`.",
    )
    cn_group.add_argument(
        "--no-cn",
        dest="cn",
        default=None,
        action="store_false",
        help="Deprecated alias for removing `cn` from the selected CJK locales.",
    )
    deprecated_cn_group.add_argument(
        "--cn-narrow",
        action="store_true",
        help="Deprecated alias for `--cjk-narrow` when targeting `cn`; conflicts with `--no-cjk-narrow`.",
    )
    deprecated_cn_group.add_argument(
        "--cn-scale-factor",
        type=_scale_factor,
        help="Deprecated alias for `--cjk-scale-factor` when targeting `cn`; conflicts with a different `--cjk-scale-factor`.",
    )
    deprecated_cn_group.add_argument(
        "--cn-both",
        action="store_true",
        help="Deprecated alias for `--cjk-both`.",
    )
    deprecated_cn_group.add_argument(
        "--cn-rebuild",
        action="store_true",
        help=argparse.SUPPRESS,
    )


def build_parser(version: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Builder and optimizer for Maple Mono",
    )
    _add_general_arguments(parser, version)
    _add_feature_arguments(parser)
    _add_build_arguments(parser)
    _add_nerd_font_arguments(parser)
    _add_cjk_arguments(parser)
    _add_deprecated_cn_arguments(parser)
    return parser


def parse_args(
    args: list[str] | None = None, version: str | None = None
) -> argparse.Namespace:
    parser = build_parser(version=version)
    options = parser.parse_args(args)
    if options.googlefonts:
        operational = {"googlefonts", "dry", "cache", "archive", "qa"}
        if any(
            value != parser.get_default(key)
            for key, value in vars(options).items()
            if key not in operational
        ):
            parser.error(
                "--googlefonts builds the fixed sources/config.yaml recipe; "
                "only --dry, --no-cache, --archive and --qa are supported"
            )
    return options


__all__ = ["build_parser", "parse_args"]
