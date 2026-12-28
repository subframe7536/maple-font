import os
import unittest
from pathlib import Path
from unittest.mock import DEFAULT, patch

from scripts.tests.helpers import scratch
from scripts.utils.files import atomic_output


class WindowsLockError(PermissionError):
    winerror = 5


class AtomicOutputTest(unittest.TestCase):
    def test_transient_lock_retries_only_the_replace(self) -> None:
        with scratch() as tmp:
            target = Path(tmp) / "build-cache.json"
            target.write_bytes(b"old")
            with (
                patch("scripts.utils.files.time.sleep") as sleep,
                patch(
                    "os.replace",
                    wraps=os.replace,
                    side_effect=[WindowsLockError(), DEFAULT],
                ),
                atomic_output(target) as staging,
            ):
                staging.write_bytes(b"new")
            sleep.assert_called_once()
            self.assertEqual(target.read_bytes(), b"new")
            self.assertFalse(staging.exists())

    def test_persistent_lock_preserves_original_and_cleans_staging(self) -> None:
        with scratch() as tmp:
            target = Path(tmp) / "build-cache.json"
            target.write_bytes(b"old")
            with (
                patch("scripts.utils.files.time.sleep") as sleep,
                patch("os.replace", side_effect=WindowsLockError()),
                self.assertRaises(WindowsLockError),
                atomic_output(target) as staging,
            ):
                staging.write_bytes(b"new")
            self.assertGreater(sleep.call_count, 0)
            self.assertEqual(target.read_bytes(), b"old")
            self.assertFalse(staging.exists())

    def test_unrelated_error_fails_immediately(self) -> None:
        with (
            scratch() as tmp,
            patch("scripts.utils.files.time.sleep") as sleep,
            self.assertRaises(FileNotFoundError),
            atomic_output(Path(tmp) / "missing"),
        ):
            pass
        sleep.assert_not_called()
