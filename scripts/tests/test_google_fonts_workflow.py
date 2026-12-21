from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.tests.workflow_fixtures import require_bash


class GoogleFontsWorkflowTest(unittest.TestCase):
    def test_push_and_pull_request_track_build_inputs(self) -> None:
        bash = require_bash()
        workflow = yaml.safe_load(
            Path(".github/workflows/google-fonts.yml").read_text(encoding="utf-8")
        )
        paths = workflow[True]["push"]["paths"]
        self.assertLess(paths.index("sources/**"), paths.index("!sources/cjk/**"))
        self.assertTrue(
            {
                "build.py",
                "config.json",
                "scripts/__init__.py",
                "scripts/cjk/**",
                "scripts/config/**",
                "scripts/pipeline/**",
                "scripts/font_ops/**",
                "scripts/feature/**",
                "scripts/utils/**",
                "pyproject.toml",
                "requirements.txt",
                "uv.lock",
                ".github/workflows/google-fonts.yml",
            }.issubset(paths)
        )
        steps = workflow["jobs"]["detect-changes"]["steps"]
        detect = next(s["run"] for s in steps if s.get("id") == "changes")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            for path, should_run in (
                ("sources/ufo/with spaces/file", True),
                ("build.py", True),
                ("config.json", True),
                ("scripts/__init__.py", True),
                ("scripts/cjk/variable.py", True),
                ("scripts/config/resolver.py", True),
                ("scripts/pipeline/compiler/recipe.py", True),
                ("scripts/font_ops/metadata.py", True),
                ("scripts/feature/regular.py", True),
                ("scripts/utils/files.py", True),
                ("pyproject.toml", True),
                ("requirements.txt", True),
                ("uv.lock", True),
                (".github/workflows/google-fonts.yml", True),
                ("sources/cjk/base.ttf", False),
                ("scripts/tests/test_build_resolver.py", False),
                ("README.md", False),
            ):
                with self.subTest(path=path):
                    result = subprocess.run(
                        [
                            bash,
                            "-e",
                            "-c",
                            """git() {
                              [[ "$*" == "diff --name-only --no-renames -z base...head" ]]
                              printf '%s\\0' "$CHANGED_PATH"
                            }
                            """
                            + detect,
                        ],
                        env={
                            **os.environ,
                            "GITHUB_OUTPUT": str(output),
                            "EVENT_NAME": "pull_request",
                            "BASE_SHA": "base",
                            "HEAD_SHA": "head",
                            "CHANGED_PATH": path,
                        },
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        output.read_text(encoding="utf-8"),
                        f"should_run={str(should_run).lower()}\n",
                    )
                    output.unlink()
