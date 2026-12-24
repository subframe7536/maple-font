from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.utils import native
from scripts.utils.hashing import hash_file


def _create_wheel_zip(path: Path, module_name: str, body: str) -> str:
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{module_name}.py", body)
    return hash_file(path)


class NativeLoaderTest(unittest.TestCase):
    def test_detect_platform_key_returns_known_format_or_none(self) -> None:
        key = native.detect_platform_key()
        if key is not None:
            self.assertRegex(key, r"^(linux|macos|windows)-(x86_64|aarch64)")

    def test_disabled_env_returns_none_without_downloading(self) -> None:
        with (
            patch.dict(os.environ, {native.ENV_DISABLE_NATIVE: "1"}),
            patch.object(native, "ensure_native_wheel") as ensure_mock,
        ):
            self.assertIsNone(native.load_native_module())
            ensure_mock.assert_not_called()

    def test_ensure_native_wheel_verifies_sha256_and_reuses_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wheel_path = tmp_path / "sample.whl"
            sha = _create_wheel_zip(wheel_path, "fake_native_pkg", "VALUE = 42\n")
            cache_dir = tmp_path / "cache"
            cache_dir.mkdir()
            platform_key = native.detect_platform_key()
            self.assertIsNotNone(platform_key)
            assert platform_key is not None
            manifest = {
                platform_key: native.NativeWheelAsset(
                    filename="sample.whl",
                    url="https://example.invalid/sample.whl",
                    sha256=sha,
                )
            }
            (cache_dir / "sample.whl").write_bytes(wheel_path.read_bytes())

            install_dir = native.ensure_native_wheel(
                manifest=manifest,
                version="0.1.0",
                cache_dir=cache_dir,
                allow_download=False,
            )
            self.assertIsNotNone(install_dir)
            assert install_dir is not None
            self.assertTrue((install_dir / "fake_native_pkg.py").is_file())
            self.assertTrue((install_dir / native._MARKER_FILE).is_file())

            # Subsequent call hits cache even if the wheel file is removed.
            (cache_dir / "sample.whl").unlink()
            cached_dir = native.ensure_native_wheel(
                manifest=manifest,
                version="0.1.0",
                cache_dir=cache_dir,
                allow_download=False,
            )
            self.assertEqual(cached_dir, install_dir)

    def test_ensure_native_wheel_rejects_sha256_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cache_dir = tmp_path / "cache"
            cache_dir.mkdir()
            wheel_path = cache_dir / "bad.whl"
            _create_wheel_zip(wheel_path, "fake_native_pkg", "VALUE = 0\n")
            platform_key = native.detect_platform_key()
            assert platform_key is not None
            manifest = {
                platform_key: native.NativeWheelAsset(
                    filename="bad.whl",
                    url="https://example.invalid/bad.whl",
                    sha256="0" * 64,
                )
            }
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                native.ensure_native_wheel(
                    manifest=manifest,
                    version="0.1.0",
                    cache_dir=cache_dir,
                    allow_download=False,
                )
            self.assertFalse(wheel_path.exists())

    def test_load_native_module_falls_back_gracefully_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = native.load_native_module(
                manifest={},
                cache_dir=Path(tmp),
                allow_download=False,
            )
            self.assertIsNone(result)

    def test_resolve_cache_dir_uses_env_override(self) -> None:
        with patch.dict(os.environ, {native.ENV_NATIVE_CACHE_DIR: "/tmp/custom-cache"}):
            self.assertEqual(native.resolve_cache_dir(), Path("/tmp/custom-cache"))


if __name__ == "__main__":
    unittest.main()
