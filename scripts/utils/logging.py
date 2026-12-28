"""Project logging configuration for command-line entrypoints."""

from __future__ import annotations

import logging
import os
import time
from contextvars import ContextVar
from enum import StrEnum
from functools import cache

ENVIRONMENT_VARIABLE = "MAPLE_LOG_LEVEL"
DEFAULT_LEVEL_NAME = "INFO"
_HANDLER_NAME = "maple-font-stderr"


class TaskName(StrEnum):
    """Known task categories used by the project logger."""

    SYSTEM = "system"
    BUILD = "build"
    PREPARE = "prepare"
    GFTOOLS = "gftools"
    VARIABLE = "variable"
    TTF = "ttf"
    OTF = "otf"
    TTF_AUTOHINT = "ttf-autohint"
    WOFF = "woff"
    WOFF2 = "woff2"
    NERD_FONT = "nerd-font"
    CJK = "cjk"
    ARCHIVE = "archive"
    DESIGNSPACE = "designspace"
    FEA = "fea"
    NF = "nf"
    RELEASE = "release"
    PUBLISH = "publish"


_VALID_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}
logger = logging.getLogger("scripts")
logger.addHandler(logging.NullHandler())
_last_started_task: ContextVar[str | None] = ContextVar(
    "maple_last_started_log_task", default=None
)


class TaskContextFilter(logging.Filter):
    """Attach the active task to records that do not set one explicitly."""

    def filter(self, record: logging.LogRecord) -> bool:
        previous = _last_started_task.get()
        label = getattr(record, "task", None)
        if label is None:
            record.task = previous or TaskName.SYSTEM
            return True
        if previous is not None and (
            previous != label or getattr(record, "force_separator", False)
        ):
            _write_blank_line()
        _last_started_task.set(label)
        return True


class TaskStreamHandler(logging.StreamHandler):
    """Render progress updates on one line while holding the handler lock."""

    def emit(self, record: logging.LogRecord) -> None:
        complete = getattr(record, "progress_complete", None)
        if complete is None:
            super().emit(record)
            return
        try:
            self.stream.write("\r" + self.format(record) + ("\n" if complete else ""))
            self.flush()
        except Exception:
            self.handleError(record)


class TaskFormatter(logging.Formatter):
    """Keep routine INFO output compact while preserving diagnostic severity."""

    def __init__(self) -> None:
        super().__init__("%(message)s")

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        task = getattr(record, "task", "system")
        if record.levelno == logging.INFO:
            return f"[{task}] {message}"
        if record.levelno == logging.DEBUG:
            return f"> {message}"
        return f"[{record.levelname}] [{task}] {message}"


def configure_logging() -> None:
    """Configure the project logger without changing third-party logging."""
    _last_started_task.set(None)
    requested_level = os.environ.get(ENVIRONMENT_VARIABLE, DEFAULT_LEVEL_NAME).upper()
    level = _VALID_LEVELS.get(requested_level, logging.INFO)

    handler = next(
        (
            candidate
            for candidate in logger.handlers
            if candidate.get_name() == _HANDLER_NAME
        ),
        None,
    )
    if handler is None:
        handler = TaskStreamHandler()
        handler.set_name(_HANDLER_NAME)
        handler.setFormatter(TaskFormatter())
        handler.addFilter(TaskContextFilter())
        logger.addHandler(handler)

    logger.setLevel(level)
    logger.propagate = False

    if requested_level not in _VALID_LEVELS:
        logger.warning(
            "Invalid %s=%r; using %s",
            ENVIRONMENT_VARIABLE,
            requested_level,
            DEFAULT_LEVEL_NAME,
        )


def _write_blank_line() -> None:
    """Write a task separator without manufacturing an empty log record."""
    for handler in logger.handlers:
        if handler.get_name() != _HANDLER_NAME:
            continue
        handler.acquire()
        try:
            stream = getattr(handler, "stream", None)
            if stream is not None:
                stream.write("\n")
                stream.flush()
        finally:
            handler.release()


@cache
def log_task(
    task: TaskName, *, task_label: str | None = None
) -> logging.LoggerAdapter[logging.Logger]:
    """Bind a label without changing the active task until a record is emitted."""
    return logging.LoggerAdapter(
        logger, {"task": task_label or task.value}, merge_extra=True
    )


archive_log = log_task(TaskName.ARCHIVE)
build_log = log_task(TaskName.BUILD)
designspace_log = log_task(TaskName.DESIGNSPACE)
fea_log = log_task(TaskName.FEA)
gftools_log = log_task(TaskName.GFTOOLS)
nerd_font_log = log_task(TaskName.NERD_FONT)
prepare_log = log_task(TaskName.PREPARE)
ttf_autohint_log = log_task(TaskName.TTF_AUTOHINT)
woff2_log = log_task(TaskName.WOFF2)


def log_task_complete(started_at: float, summary: str | None = None) -> None:
    """Finish the active task with a stable duration and optional result summary."""
    message = f"Done in {time.monotonic() - started_at:.2f}s"
    if summary:
        message += f" ({summary})"
    logger.info(message)
