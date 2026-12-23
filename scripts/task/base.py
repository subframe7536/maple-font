from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import argparse


class Task(ABC):
    """Base class for CLI tasks exposed through ``task.py``."""

    @abstractmethod
    def register(
        self,
        subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    ) -> argparse.ArgumentParser:
        """Register this task's subcommand parser and return it."""

    @abstractmethod
    def run(self, args: argparse.Namespace) -> None:
        """Run this task with parsed CLI arguments."""
