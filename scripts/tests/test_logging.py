import unittest
from contextvars import Context
from io import StringIO
from unittest.mock import patch

from scripts.utils.downloads import log_progress
from scripts.utils.logging import (
    TaskContextFilter,
    TaskFormatter,
    TaskName,
    TaskStreamHandler,
    build_log,
    log_task,
    logger,
)


class TaskLoggingTest(unittest.TestCase):
    def test_task_adapters_are_shared_by_label(self) -> None:
        self.assertIs(build_log, log_task(TaskName.BUILD))
        cn = log_task(TaskName.CJK, task_label="cn")
        self.assertIs(cn, log_task(TaskName.CJK, task_label="cn"))
        self.assertIsNot(cn, log_task(TaskName.CJK, task_label="jp"))

    def test_download_progress_keeps_the_build_label(self) -> None:
        stream = StringIO()
        handler = TaskStreamHandler(stream)
        handler.setFormatter(TaskFormatter())
        handler.addFilter(TaskContextFilter())
        with self.assertLogs(logger, "INFO"):
            logger.addHandler(handler)
            context = Context()
            context.run(log_progress, "0%")
            context.run(log_progress, "100%", complete=True)
            context.run(logger.info, "Finished")
        self.assertEqual(
            stream.getvalue(), "\r[build] 0%\r[build] 100%\n[build] Finished\n"
        )

    def test_only_emitted_tasks_change_the_label(self) -> None:
        task_filter = TaskContextFilter()
        logger.addFilter(task_filter)
        self.addCleanup(logger.removeFilter, task_filter)
        with (
            self.assertLogs(logger, "INFO") as logs,
            patch("scripts.utils.logging._write_blank_line") as separator,
        ):
            context = Context()
            context.run(log_task(TaskName.CJK, task_label="cn").info, "Merge")
            build = context.run(log_task, TaskName.BUILD)
            context.run(build.debug, "Filtered")
            context.run(logger.info, "Still merging")
            context.run(build.warning, "Download")
            context.run(logger.info, "Finished")
            separator.assert_called_once_with()
            self.assertEqual(
                [getattr(record, "task", None) for record in logs.records],
                ["cn", "cn", "build", "build"],
            )
