import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

from scripts.pipeline.command import run_command
from scripts.utils.errors import BuildDependencyError
from scripts.utils.logging import ENVIRONMENT_VARIABLE, logger

log_levels: list[str | None] = []


def never_called(_cfg) -> None:
    raise AssertionError("--dry must not build")


def missing_dependency(_cfg) -> None:
    raise BuildDependencyError("FontForge is missing")


def record_log_level(_cfg) -> None:
    log_levels.append(os.environ.get(ENVIRONMENT_VARIABLE))


class CommandTest(unittest.TestCase):
    def test_dry_prints_the_resolved_config_and_does_not_build(self) -> None:
        out = io.StringIO()
        with (
            patch.dict(os.environ, {"GITHUB_ACTIONS": "1"}),
            contextlib.redirect_stdout(out),
        ):
            run_command(never_called, ["--dry", "--format", "ttf"])
        config = json.loads(out.getvalue())
        self.assertEqual(config["behavior"]["formats"], ["ttf"])

    def test_missing_dependency_exits_with_status_one(self) -> None:
        with self.assertLogs(logger, "ERROR"), self.assertRaises(SystemExit) as raised:
            run_command(missing_dependency, ["--format", "ttf"])
        self.assertEqual(raised.exception.code, 1)

    def test_debug_flag_sets_the_log_level_only_during_the_run(self) -> None:
        log_levels.clear()
        with patch.dict(os.environ, clear=False):
            os.environ.pop(ENVIRONMENT_VARIABLE, None)
            run_command(record_log_level, ["--debug", "--format", "ttf"])
            self.assertNotIn(ENVIRONMENT_VARIABLE, os.environ)
        self.assertEqual(log_levels, ["DEBUG"])


if __name__ == "__main__":
    unittest.main()
