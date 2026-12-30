"""CLI setup shared by the build entry points."""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from os import environ
from typing import TYPE_CHECKING

from scripts.config.cli.args import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.pipeline.paths import OUT, target_styles
from scripts.utils.errors import BuildDependencyError
from scripts.utils.logging import (
    ENVIRONMENT_VARIABLE,
    build_log,
    configure_logging,
    logger,
)
from scripts.utils.process import is_ci
from scripts.utils.version import version_tag

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from scripts.config.base import ResolvedConfig


@contextmanager
def debug_logging(enabled: bool) -> Generator[None]:
    """Make child processes log at DEBUG as well, unless the user chose a level."""
    if not enabled or ENVIRONMENT_VARIABLE in environ:
        yield
        return
    environ[ENVIRONMENT_VARIABLE] = "DEBUG"
    try:
        yield
    finally:
        del environ[ENVIRONMENT_VARIABLE]


def print_config(cfg: ResolvedConfig) -> None:
    """Print the resolved build config, as bare JSON in CI."""
    text = json.dumps(cfg.to_dict(), indent=4)
    print(text if is_ci() else f"resolved_config: {text}")


def run_command[T](
    run: Callable[[ResolvedConfig], T],
    args: list[str] | None = None,
    version: str | None = None,
) -> T | None:
    """Parse CLI options, resolve config and call the build function."""
    version = version or version_tag()
    options = parse_args(args, version=version)
    with debug_logging(options.debug):
        try:
            configure_logging()
            try:
                cfg = BuildConfigResolver(version_tag=version).resolve(options)
            except ValueError as error:
                # Invalid options or config.json: report them without a traceback.
                logger.error("Invalid configuration: %s", error)
                raise SystemExit(2) from error
            if options.dry:
                print_config(cfg)
                return None
            return run(cfg)
        except BuildDependencyError as error:
            logger.error("Build failed: %s", error)
            raise SystemExit(1) from error


def announce_build(cfg: ResolvedConfig) -> float:
    """Log what is about to be built and return the start time."""
    if cfg.googlefonts:
        build_log.info("Build Google Fonts delivery from sources/config.yaml")
        return time.time()
    cjk_entries = cfg.get_selected_cjk_entries()
    cjk_summary = "off"
    if cjk_entries:
        locales = ", ".join(entry.display_name for entry in cjk_entries)
        cjk_summary = f"{cfg.cjk_output_format} ({locales})"
    options = [
        label
        for enabled, label in (
            (cfg.use_hinted, "hinting"),
            (cfg.enable_ligature, "ligatures"),
        )
        if enabled
    ]
    styles = target_styles(cfg)
    details = [
        f"  Formats: {', '.join(item.upper() for item in cfg.formats)}",
        f"  Styles: {', '.join(styles) if styles else 'all'}",
        f"  Options: {', '.join(options) or 'none'}",
        f"  Nerd Font: {'on' if cfg.nerd_font.enable else 'off'}",
        f"  CJK: {cjk_summary}",
        f"  Cache: {'on' if cfg.cache else 'off'}",
    ]
    if cfg.archive:
        details.append("  Archive: on")
    if cfg.width != "default":
        details.append(
            f"  Width: {cfg.width} ({cfg.glyph_width} -> {cfg.get_target_width()}, "
            f"suffix {cfg.get_width_name()})"
        )
    if cfg.line_height != 1:
        details.append(f"  Line height: {cfg.line_height:g}")
    build_log.info(
        "%s %s\n%s",
        cfg.family_name,
        cfg.version_str.removeprefix("Version "),
        "\n".join(details),
    )
    return time.time()


def announce_finish(cfg: ResolvedConfig, started: float) -> None:
    if cfg.googlefonts:
        build_log.info(
            "Google Fonts delivery completed in %.2fs: %s",
            time.time() - started,
            OUT.resolve(),
        )
        return
    cjk_entries = cfg.get_selected_cjk_entries()
    build_log.info(
        "Build completed, took %.2fs:\n"
        "  Directory: %s\n"
        "  Family: %s\n"
        "  Width: %s units\n"
        "  Feature configuration: %s\n"
        "  Nerd Font: %s\n"
        "  CJK: %s",
        time.time() - started,
        OUT.resolve(),
        cfg.family_name,
        cfg.get_target_width(),
        cfg.freeze_config_str or "default config",
        "built" if cfg.nerd_font.enable else "not built",
        ", ".join(entry.locale_name for entry in cjk_entries) or "none",
    )
