from __future__ import annotations

import shutil
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.config.cli.args import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.utils.files import TEMP_DIR
from scripts.utils.version import version_tag

if TYPE_CHECKING:
    from scripts.config.base import ResolvedConfig


def resolve(*args: str) -> ResolvedConfig:
    """Resolve the repository's config.json plus CLI arguments, as build.py does."""
    tag = version_tag()
    return BuildConfigResolver(version_tag=tag).resolve(
        parse_args(list(args), version=tag)
    )


ROOT = Path(__file__).resolve().parents[2]
# Scratch space stays inside fonts/.cache/temp (and out of git) instead of the system temp dir.
SCRATCH = ROOT / TEMP_DIR / "tests"
_case_counter = count()


class ScratchDir:
    """An ordinary directory under ``fonts/.cache/temp/tests/`` removed on cleanup."""

    def __init__(self, path: Path) -> None:
        self.name = str(path)
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)

    def cleanup(self) -> None:
        shutil.rmtree(self.name, ignore_errors=True)

    def __enter__(self) -> str:
        return self.name

    def __exit__(self, *_exc: object) -> None:
        self.cleanup()


def scratch() -> ScratchDir:
    """A fresh directory under ``fonts/.cache/temp/tests/`` that is removed when the test is done."""
    return ScratchDir(SCRATCH / f"case-{next(_case_counter)}")
