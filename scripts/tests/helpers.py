from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.config.cli import parse_args
from scripts.config.resolver import BuildConfigResolver

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig


def resolve(*args: str) -> ResolvedConfig:
    """Resolve the repository's config.json plus CLI arguments, as build.py does."""
    return BuildConfigResolver().resolve(parse_args(list(args)))
