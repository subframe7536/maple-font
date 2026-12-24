from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from scripts.cjk.archive import ArchiveDigestMismatch
from scripts.cjk.assets import CJKBaseArchiveStore, install_files
from scripts.pipeline.selection import cjk_outputs
from scripts.tests.helpers import resolve, scratch


class InstallFilesTest(unittest.TestCase):
    def test_rolls_back_previous_files_when_swap_fails(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            staged = root / "staged"
            staged.mkdir()
            target_dir = root / "out"
            target_dir.mkdir()
            first = target_dir / "a.ttf"
            second = target_dir / "b.ttf"
            first.write_bytes(b"old-a")
            second.write_bytes(b"old-b")
            (staged / "a.ttf").write_bytes(b"new-a")
            (staged / "b.ttf").write_bytes(b"new-b")

            original_replace = Path.replace
            calls = 0

            def failing_replace(self_path: Path, target: Path) -> Path:
                nonlocal calls
                if self_path == staged / "b.ttf":
                    calls += 1
                    raise OSError("simulated swap failure")
                return original_replace(self_path, target)

            with (
                patch.object(Path, "replace", failing_replace),
                self.assertRaises(OSError),
            ):
                install_files(staged, [first, second])

            self.assertEqual(calls, 1)
            self.assertEqual(first.read_bytes(), b"old-a")
            self.assertEqual(second.read_bytes(), b"old-b")


class ArchiveStoreQuarantineTest(unittest.TestCase):
    def test_quarantines_stale_managed_archive_on_digest_mismatch(self) -> None:
        with scratch() as tmp:
            cfg = resolve("--cjk", "jp", "--format", "ttf")
            (output,) = cjk_outputs(cfg)
            config = replace(
                output.entry.build_config,
                output=replace(output.entry.build_config.output, dir=Path(tmp)),
            )
            managed = config.output.dir / config.output.archive_name
            managed.write_bytes(b"stale-zip")
            store = CJKBaseArchiveStore("https://github.com")

            with (
                patch("scripts.cjk.assets.published_digest", return_value="a" * 64),
                patch.object(
                    store,
                    "_install_static_archive",
                    side_effect=ArchiveDigestMismatch("mismatch"),
                ),
            ):
                ok = store.install_static_base("jp", config, remote=False)

            self.assertFalse(ok)
            self.assertFalse(managed.exists())
            self.assertTrue(managed.with_suffix(".stale.zip").is_file())


if __name__ == "__main__":
    unittest.main()
