from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from scripts.config.cli import parse_args
from scripts.config.resolver import BuildConfigResolver

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig


def resolve(*args: str) -> ResolvedConfig:
    """Resolve the repository's config.json plus CLI arguments, as build.py does."""
    return BuildConfigResolver().resolve(parse_args(list(args)))


ROOT = Path(__file__).resolve().parents[2]
# Scratch space stays inside the project (and out of git) instead of the system temp dir.
SCRATCH = ROOT / ".tmp"


def scratch() -> TemporaryDirectory[str]:
    """A fresh directory under ``.tmp/`` that is removed when the test is done."""
    SCRATCH.mkdir(exist_ok=True)
    return TemporaryDirectory(dir=SCRATCH)
