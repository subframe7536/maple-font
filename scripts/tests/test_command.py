import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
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
        # Run the workflow's parser directly and check its NUL-delimited interface.
        command = shlex.split(lines[start + 1])
        self.assertEqual(command[:2], ["python", "-c"])
        self.assertEqual(command[3:], [">", "$extra_args_file"])
        self.assertEqual(
            lines[start + 2], "mapfile -d '' -t extra_args < \"$extra_args_file\""
        )

        for arguments, expected in (
            ("", b""),
            (
                '--feat "cv01,ss02" --width "narrow"',
                b"--feat\0cv01,ss02\0--width\0narrow\0",
            ),
            ('--name "Maple Mono" ""', b"--name\0Maple Mono\0\0"),
            ('--feat "unclosed', None),
        ):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    [sys.executable, "-c", command[2]],
                    env={**os.environ, "EXTRA_BUILD_ARGS": arguments},
                    capture_output=True,
                    check=False,
                )
                if expected is None:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, b"")
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, expected)

    def test_custom_workflow_wires_disable_feat_input(self) -> None:
        workflow = Path(".github/workflows/custom.yml").read_text(encoding="utf-8")
        self.assertIn("disable_feat:", workflow)
        self.assertIn("DISABLE_FEATURES: ${{ inputs.disable_feat }}", workflow)
        self.assertIn('build_args+=(--disable-feat "$DISABLE_FEATURES")', workflow)


if __name__ == "__main__":
    unittest.main()
