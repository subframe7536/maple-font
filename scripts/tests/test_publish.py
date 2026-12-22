from __future__ import annotations

import json
import unittest
from pathlib import Path

from scripts.task.matrix import (
    expected_release_archives,
    release_build_steps,
    release_matrix,
    resolve_release_task,
)
from scripts.task.publish import prepare_release_assets
from scripts.tests.helpers import scratch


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


if __name__ == "__main__":
    unittest.main()
