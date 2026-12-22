"""CLI setup shared by the build entry points."""

from __future__ import annotations

import json
from contextlib import contextmanager
from os import environ
from typing import TYPE_CHECKING

from scripts.config.cli import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.utils.errors import BuildDependencyError
from scripts.utils.logging import ENVIRONMENT_VARIABLE, configure_logging, logger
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


def run_command(
    run: Callable[[ResolvedConfig], None],
    args: list[str] | None = None,
    version: str | None = None,
) -> None:
    """Parse CLI options, resolve config and call the build function."""
    version = version or version_tag()
    options = parse_args(args, version=version)
    with debug_logging(options.debug):
        try:
            configure_logging()
            cfg = BuildConfigResolver(version_tag=version).resolve(options)
            if options.dry:
                print_config(cfg)
            else:
                run(cfg)
        except BuildDependencyError as error:
            logger.error("Build failed: %s", error)
            raise SystemExit(1) from error
