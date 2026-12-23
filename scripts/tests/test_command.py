import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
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

    def test_custom_workflow_shlex_parsing_and_error_propagation(self) -> None:
        workflow = Path(".github/workflows/custom.yml").read_text(encoding="utf-8")
        lines = [line.strip() for line in workflow.splitlines()]
        start = next(i for i, line in enumerate(lines) if "extra_args_file=" in line)
        snippet = "\n".join(lines[start : start + 3])

        def run_snippet(extra_build_args: str) -> subprocess.CompletedProcess[str]:
            with tempfile.TemporaryDirectory() as tmp:
                env = {
                    **os.environ,
                    "RUNNER_TEMP": tmp,
                    "EXTRA_BUILD_ARGS": extra_build_args,
                }
                script = (
                    f"{snippet}\n"
                    f'"{sys.executable}" -c '
                    "'import json, sys; print(json.dumps(sys.argv[1:]))' "
                    '"${extra_args[@]}"\n'
                )
                return subprocess.run(
                    ["bash", "-euo", "pipefail", "-c", script],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )

        empty = run_snippet("")
        self.assertEqual(empty.returncode, 0, empty.stderr)
        self.assertEqual(json.loads(empty.stdout), [])

        quoted = run_snippet('--feat "cv01,ss02" --width "narrow"')
        self.assertEqual(quoted.returncode, 0, quoted.stderr)
        self.assertEqual(
            json.loads(quoted.stdout), ["--feat", "cv01,ss02", "--width", "narrow"]
        )

        broken = run_snippet('--feat "unclosed')
        self.assertNotEqual(broken.returncode, 0)


if __name__ == "__main__":
    unittest.main()
