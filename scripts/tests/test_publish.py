from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.task import publish as publish_module
from scripts.task.matrix import (
    expected_release_archives,
    release_build_steps,
    release_matrix,
    resolve_release_task,
)
from scripts.task.publish import build_release_task, prepare_release_assets
from scripts.tests.helpers import scratch
from scripts.utils.files import archive_fonts


class PublishMatrixTest(unittest.TestCase):
    def test_matrix_and_build_steps_cover_expected_archives(self) -> None:
        matrix = release_matrix()
        self.assertEqual(len(matrix["task"]), 12)
        task = resolve_release_task("bundle-default-default")
        steps = release_build_steps(task)
        self.assertGreaterEqual(len(steps), 6)
        with self.assertRaises(ValueError):
            resolve_release_task("bundle-unknown")

    def test_prepare_release_assets_validates_exact_inventory(self) -> None:
        with scratch() as tmp:
            release_dir = Path(tmp)
            expected = expected_release_archives()
            for name in expected:
                (release_dir / name).write_bytes(b"zip")

            prepare_release_assets(release_dir)
            manifest = json.loads(
                (release_dir / "release-manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(set(manifest["archives"]), expected)

            (release_dir / "extra.zip").write_bytes(b"zip")
            with self.assertRaises(ValueError):
                prepare_release_assets(release_dir)

    def test_full_release_matrix_groups_nf_and_cjk_by_hinting(self) -> None:
        matrix = release_matrix()
        self.assertEqual(len(matrix["task"]), 12)
        expected_all = expected_release_archives()
        self.assertEqual(len(expected_all), 176)
        for task_id in matrix["task"]:
            task = resolve_release_task(task_id)
            steps = release_build_steps(task)
            produced = {
                f"{task.family_name}-{archive.directory}{archive.suffix}.zip"
                if not archive.directory.startswith("Variable")
                else f"{task.family_name}-"
                + (
                    "VF"
                    if archive.directory == "Variable"
                    else f"{archive.directory.removeprefix('Variable-')}-VF"
                )
                + f"{archive.suffix}.zip"
                for step in steps
                for archive in step.archives
            }
            self.assertEqual(produced, set(task.archive_names()))
            if task.width.full_release:
                self.assertEqual(len(steps), 8)
                self.assertIn("--hinted", steps[0].args)
                self.assertNotIn("--cjk", steps[0].args)
                self.assertIn("--hinted", steps[1].args)
                self.assertIn("--cjk", steps[1].args)
                self.assertIn("--no-hinted", steps[2].args)
                self.assertNotIn("--cjk", steps[2].args)
                self.assertIn("--no-hinted", steps[3].args)
                self.assertIn("--cjk", steps[3].args)


if __name__ == "__main__":
    unittest.main()
