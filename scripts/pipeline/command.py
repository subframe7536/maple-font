"""Command-line plumbing around a build function."""

from __future__ import annotations

import json
from contextlib import contextmanager
from functools import update_wrapper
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


class Command:
    """Turn ``run(cfg)`` into a command-line entry point.

    Calling the command with ``build.py`` style arguments parses them, sets up
    logging, resolves the config and calls ``run``. ``--dry`` prints the config
    instead, and a missing build dependency becomes exit status 1.
    """

    def __init__(self, run: Callable[[ResolvedConfig], None]) -> None:
        self.run = run
        update_wrapper(self, run)

    def __call__(
        self, args: list[str] | None = None, version: str | None = None
    ) -> None:
        version = version or version_tag()
        options = parse_args(args, version=version)
        with debug_logging(options.debug):
            try:
                configure_logging()
                cfg = BuildConfigResolver(version_tag=version).resolve(options)
                if options.dry:
                    self.print_config(cfg)
                else:
                    self.run(cfg)
            except BuildDependencyError as error:
                logger.error("Build failed: %s", error)
                raise SystemExit(1) from error

    @staticmethod
    def print_config(cfg: ResolvedConfig) -> None:
        text = json.dumps(cfg.to_dict(), indent=4)
        # CI parses the output, so it gets the bare JSON.
        print(text if is_ci() else f"resolved_config: {text}")
