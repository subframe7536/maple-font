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
    def test_matrix_prioritizes_full_builds(self) -> None:
        tasks = [resolve_release_task(name) for name in release_matrix()["task"]]
        self.assertEqual(
            [task.width.full_release for task in tasks], [True] * 4 + [False] * 8
        )

    def test_rejects_skipped_or_partial_builds_before_touching_archives(self) -> None:
        with scratch() as tmp, patch.object(publish_module, "build_main") as build:
            old = Path(tmp, "old.zip")
            old.write_bytes(b"previous")
            for flag in ("--dry", "-d", "--dr", "--debug", "--least-styles"):
                with (
                    self.subTest(flag=flag),
                    self.assertRaisesRegex(ValueError, "Release builds"),
                ):
                    build_release_task("bundle-default-default", flag, Path(tmp))
                self.assertEqual(old.read_bytes(), b"previous")
            build.assert_not_called()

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

    def test_build_release_task_writes_directly_without_hash_or_copy(self) -> None:
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                Path("OFL.txt").write_text("license", encoding="utf-8")
                stale = Path("release-task/stale.zip")
                stale.parent.mkdir(parents=True, exist_ok=True)
                stale.write_bytes(b"stale")

                task = resolve_release_task("bundle-default-default")
                steps = release_build_steps(task)
                step_index = 0

                def fake_build_main(_args: list[str]) -> dict[str, list[Path]]:
                    nonlocal step_index
                    outputs = {}
                    cfg = Path("fonts/build-config.json")
                    cfg.parent.mkdir(parents=True, exist_ok=True)
                    cfg.write_text("{}", encoding="utf-8")
                    for spec in steps[step_index].archives:
                        target_dir = Path("fonts") / spec.directory
                        target_dir.mkdir(parents=True, exist_ok=True)
                        font = target_dir / "MapleMono-Regular.ttf"
                        font.write_bytes(b"ttf")
                        (target_dir / "Stale.ttf").write_bytes(b"old")
                        outputs[spec.directory] = [font]
                    step_index += 1
                    return outputs

                with (
                    patch.object(
                        publish_module, "build_main", side_effect=fake_build_main
                    ),
                    patch.object(
                        publish_module.shutil,
                        "copy2",
                        side_effect=AssertionError("unexpected copy2"),
                    ),
                    patch(
                        "scripts.utils.files.hash_file",
                        side_effect=AssertionError("unexpected hash"),
                    ),
                ):
                    build_release_task("bundle-default-default")

                actual = {p.name for p in Path("release-task").glob("*.zip")}
                self.assertEqual(actual, set(task.archive_names()))
                self.assertFalse(stale.exists())

                ref_dir = Path("ref-archive")
                _, ref_name = archive_fonts(
                    Path("fonts/NF"),
                    str(ref_dir),
                    task.family_name,
                    "",
                    "fonts/build-config.json",
                    files=[Path("fonts/NF/MapleMono-Regular.ttf")],
                    compute_hash=True,
                )
                with (
                    ZipFile(Path("release-task") / f"{ref_name}.zip") as direct_zip,
                    ZipFile(ref_dir / f"{ref_name}.zip") as ref_zip,
                ):
                    self.assertEqual(direct_zip.namelist(), ref_zip.namelist())
                    self.assertNotIn("Stale.ttf", direct_zip.namelist())
            finally:
                os.chdir(previous)

    def test_build_release_task_cleans_output_dir_on_failure(self) -> None:
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                output_dir = Path("release-task")
                with (
                    patch.object(
                        publish_module,
                        "build_main",
                        side_effect=RuntimeError("boom"),
                    ),
                    self.assertRaises(RuntimeError),
                ):
                    build_release_task("bundle-default-default", output_dir=output_dir)
                self.assertFalse(output_dir.exists())
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
