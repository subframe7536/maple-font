from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import patch
from zipfile import ZipFile

from scripts.pipeline import main as build_main
from scripts.pipeline.format.nerd_font.static import NerdFont
from scripts.pipeline.format.nerd_font.variable import NerdFontVariable
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.main import uses_native_accelerator
from scripts.tests.helpers import SCRATCH, scratch
from scripts.utils import native
from scripts.utils.hashing import hash_file

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.pipeline.output import Layout, Output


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

    def test_default_manifest_url_targets_build_font_wheel_tag(self) -> None:
        self.assertEqual(native.NATIVE_RELEASE_TAG, "build-font-wheel")
        self.assertTrue(
            native.NATIVE_MANIFEST_URL.endswith(
                "/releases/download/build-font-wheel/manifest.json"
            )
        )
        with patch.dict(
            os.environ,
            {native.ENV_NATIVE_MANIFEST_URL: "https://example.invalid/custom.json"},
        ):
            self.assertEqual(
                native.resolve_manifest_url(), "https://example.invalid/custom.json"
            )

    def test_parse_native_manifest_validates_entries(self) -> None:
        valid_sha = "a" * 64
        parsed = native.parse_native_manifest(
            {
                "wheels": {
                    "linux-x86_64-gnu": {
                        "filename": "pkg.whl",
                        "url": "https://example.invalid/pkg.whl",
                        "sha256": valid_sha.upper(),
                    },
                    "bad-sha": {
                        "filename": "bad.whl",
                        "url": "https://example.invalid/bad.whl",
                        "sha256": "1234",
                    },
                    "missing-url": {"filename": "x.whl", "sha256": valid_sha},
                }
            }
        )
        self.assertEqual(set(parsed), {"linux-x86_64-gnu"})
        self.assertEqual(parsed["linux-x86_64-gnu"].sha256, valid_sha)

    def test_resolve_native_manifest_refreshes_cache_and_falls_back(self) -> None:
        sha = "b" * 64
        payload = {
            "tag": "build-font-wheel",
            "wheels": {
                "linux-x86_64-gnu": {
                    "filename": "sample.whl",
                    "url": "https://example.invalid/sample.whl",
                    "sha256": sha,
                }
            },
        }
        with scratch() as tmp:
            cache_dir = Path(tmp)

            def fake_download(_url: str, dest: str, **_kwargs: object) -> None:
                Path(dest).write_text(json.dumps(payload), encoding="utf-8")

            with patch.object(native, "download_file", side_effect=fake_download):
                resolved = native.resolve_native_manifest(
                    cache_dir=cache_dir, allow_download=True
                )
            self.assertEqual(resolved["linux-x86_64-gnu"].sha256, sha)
            self.assertTrue((cache_dir / native.NATIVE_MANIFEST_FILENAME).is_file())

            # Offline read reuses cached manifest without touching network.
            with patch.object(native, "download_file") as dl_mock:
                offline = native.resolve_native_manifest(
                    cache_dir=cache_dir, allow_download=False
                )
                dl_mock.assert_not_called()
            self.assertEqual(offline["linux-x86_64-gnu"].sha256, sha)

            # Refresh failure preserves the existing valid cache.
            with patch.object(
                native, "download_file", side_effect=OSError("network down")
            ):
                fallback = native.resolve_native_manifest(
                    cache_dir=cache_dir, allow_download=True
                )
            self.assertEqual(fallback["linux-x86_64-gnu"].sha256, sha)

    def test_resolve_native_manifest_respects_max_age_ttl(self) -> None:
        sha = "c" * 64
        payload = {
            "tag": "build-font-wheel",
            "wheels": {
                "linux-x86_64-gnu": {
                    "filename": "ttl.whl",
                    "url": "https://example.invalid/ttl.whl",
                    "sha256": sha,
                }
            },
        }
        with scratch() as tmp:
            cache_dir = Path(tmp)
            manifest_path = cache_dir / native.NATIVE_MANIFEST_FILENAME
            manifest_path.write_text(json.dumps(payload), encoding="utf-8")

            with patch.object(native, "download_file") as dl_mock:
                resolved = native.resolve_native_manifest(
                    cache_dir=cache_dir,
                    allow_download=True,
                    max_age_seconds=3600.0,
                )
                dl_mock.assert_not_called()
            self.assertEqual(resolved["linux-x86_64-gnu"].sha256, sha)

            # Backdate mtime beyond TTL to force a refresh attempt.
            old_time = manifest_path.stat().st_mtime - 7200.0
            os.utime(manifest_path, (old_time, old_time))

            def fake_download(_url: str, dest: str, **_kwargs: object) -> None:
                Path(dest).write_text(json.dumps(payload), encoding="utf-8")

            with patch.object(
                native, "download_file", side_effect=fake_download
            ) as dl_mock:
                native.resolve_native_manifest(
                    cache_dir=cache_dir,
                    allow_download=True,
                    max_age_seconds=3600.0,
                )
                dl_mock.assert_called_once()

    def test_ensure_native_wheel_verifies_sha256_and_reuses_cache(self) -> None:
        with scratch() as tmp:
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

    def test_ensure_native_wheel_redownloads_when_rolling_asset_changes(self) -> None:
        with scratch() as tmp:
            tmp_path = Path(tmp)
            cache_dir = tmp_path / "cache"
            cache_dir.mkdir()
            old_wheel = cache_dir / "rolling.whl"
            _create_wheel_zip(old_wheel, "fake_native_pkg", "VALUE = 1\n")
            new_wheel_src = tmp_path / "rolling-new.whl"
            new_sha = _create_wheel_zip(new_wheel_src, "fake_native_pkg", "VALUE = 2\n")
            platform_key = native.detect_platform_key()
            assert platform_key is not None
            manifest = {
                platform_key: native.NativeWheelAsset(
                    filename="rolling.whl",
                    url="https://example.invalid/rolling.whl",
                    sha256=new_sha,
                )
            }

            def fake_download(_url: str, dest: str, **_kwargs: object) -> None:
                Path(dest).write_bytes(new_wheel_src.read_bytes())

            with patch.object(
                native, "download_file", side_effect=fake_download
            ) as dl_mock:
                install_dir = native.ensure_native_wheel(
                    manifest=manifest,
                    version="0.1.0",
                    cache_dir=cache_dir,
                    allow_download=True,
                )
                dl_mock.assert_called_once()
            assert install_dir is not None
            self.assertIn("VALUE = 2", (install_dir / "fake_native_pkg.py").read_text())

    def test_ensure_native_wheel_rejects_sha256_mismatch(self) -> None:
        with scratch() as tmp:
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
        with (
            scratch() as tmp,
            patch.dict(sys.modules),
            patch.object(
                native, "import_module", side_effect=ModuleNotFoundError
            ) as load,
            patch.object(native, "is_native_disabled", return_value=False),
        ):
            sys.modules.pop(native.MODULE_NAME, None)
            result = native.load_native_module(
                manifest={},
                cache_dir=Path(tmp),
                allow_download=False,
            )
            load.assert_called_once_with(native.MODULE_NAME)
            self.assertIsNone(result)

    def test_resolve_cache_dir_uses_env_override(self) -> None:
        with (
            scratch() as tmp,
            patch.dict(os.environ, {native.ENV_NATIVE_CACHE_DIR: tmp}),
        ):
            self.assertEqual(native.resolve_cache_dir(), Path(tmp))

    def test_uses_native_accelerator_only_for_nf_or_cjk_outputs(self) -> None:
        self.assertFalse(uses_native_accelerator([]))
        self.assertFalse(uses_native_accelerator([object.__new__(Ttf)]))
        self.assertTrue(uses_native_accelerator([object.__new__(NerdFont)]))
        self.assertTrue(uses_native_accelerator([object.__new__(NerdFontVariable)]))

        fp_nf = object.__new__(NerdFont)
        fp_nf.cfg = cast(
            "ResolvedConfig", SimpleNamespace(uses_font_patcher=lambda: True)
        )
        self.assertFalse(uses_native_accelerator([fp_nf]))

        prebuilt_nf = object.__new__(NerdFont)
        prebuilt_nf.cfg = cast(
            "ResolvedConfig", SimpleNamespace(uses_font_patcher=lambda: False)
        )
        self.assertTrue(uses_native_accelerator([prebuilt_nf]))

    def test_default_resolve_manifest_does_not_download(self) -> None:
        with (
            scratch() as tmp,
            patch.object(native, "download_file") as dl_mock,
        ):
            self.assertEqual(native.resolve_native_manifest(cache_dir=Path(tmp)), {})
            dl_mock.assert_not_called()

    def test_compile_and_postprocess_warms_native_lazily_per_group(self) -> None:
        events: list[str] = []

        class FakeTtfGroup(Ttf):
            @property
            def group(self) -> type[FakeTtfGroup]:
                return FakeTtfGroup

            def files(self, directory: Path) -> list[Path]:
                del directory
                return []

            @classmethod
            def postprocess_all(
                cls, outputs: list[Output], layout: Layout, executor: Executor
            ) -> None:
                del layout, executor
                events.append(f"post:{outputs[0].name}")

        ttf_out = object.__new__(FakeTtfGroup)
        ttf_out.name = "ttf"

        nf_out = object.__new__(NerdFontVariable)
        nf_out.name = "nf_vf"

        nf_out2 = object.__new__(NerdFontVariable)
        nf_out2.name = "nf_vf_2"

        cfg = cast(
            "ResolvedConfig",
            SimpleNamespace(github_mirror="https://github.com", pool_size=1),
        )
        layout: Layout = {o.name: SCRATCH for o in (ttf_out, nf_out, nf_out2)}

        def fake_compile(_cfg, _stale, _executor) -> None:
            events.append("compile")

        def fake_load(**kwargs: object) -> None:
            events.append(f"load:{kwargs.get('allow_download')}")

        def fake_nf_postprocess(outputs, _layout, _executor) -> None:
            events.append(f"post:{outputs[0].name}")

        with (
            patch.object(build_main, "compile_fonts", side_effect=fake_compile),
            patch.object(build_main, "load_native_module", side_effect=fake_load),
            patch.object(build_main, "require_files"),
            patch.object(NerdFontVariable, "files", return_value=[]),
            patch.object(
                NerdFontVariable, "postprocess_all", side_effect=fake_nf_postprocess
            ),
        ):
            build_main.compile_and_postprocess(cfg, [ttf_out, nf_out, nf_out2], layout)

        self.assertEqual(
            events,
            ["compile", "post:ttf", "load:True", "post:nf_vf"],
        )

    def test_compile_and_postprocess_skips_native_download_when_compile_fails(
        self,
    ) -> None:
        nf_out = object.__new__(NerdFontVariable)
        nf_out.name = "nf_vf"
        cfg = cast(
            "ResolvedConfig",
            SimpleNamespace(github_mirror="https://github.com", pool_size=1),
        )

        with (
            patch.object(build_main, "compile_fonts", side_effect=RuntimeError("boom")),
            patch.object(build_main, "load_native_module") as load_mock,
        ):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                build_main.compile_and_postprocess(cfg, [nf_out], {"nf_vf": Path(".")})
            load_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
