from __future__ import annotations

import argparse

from scripts.task.base import Task
from scripts.task.cjk import CJKTask
from scripts.task.designspace import DesignspaceTask
from scripts.task.fea import FeaTask
from scripts.task.nf import NFTask
from scripts.task.publish import PublishTask
from scripts.task.release import ReleaseTask
from scripts.utils.logging import TaskName, configure_logging, log_task

TASKS: tuple[Task, ...] = (
    NFTask(),
    FeaTask(),
    DesignspaceTask(),
    ReleaseTask(),
    CJKTask(),
    PublishTask(),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Task script for Maple Font")
    subparsers = parser.add_subparsers(dest="command", help="Total tasks")

    for task in TASKS:
        subparser = task.register(subparsers)
        subparser.set_defaults(_task=task)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    task: Task | None = getattr(args, "_task", None)
    if task is None:
        parser.print_help()
        return
    configure_logging()
    log_task(TaskName(args.command)).info("Running task: %s", args.command)
    task.run(args)


__all__ = ["TASKS", "Task", "build_parser", "main"]
