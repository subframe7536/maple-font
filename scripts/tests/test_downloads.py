from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import py7zr

from scripts.utils.downloads import (
    download_zip_and_extract,
    github_mirror_from_config,
    resolve_cached_download,
    resolve_download_url,
    validate_archive_path,
)
from scripts.utils.errors import ArchiveMemberNotFoundError, DownloadError
from scripts.utils.hashing import hash_file


class DownloadUrlResolutionTest(unittest.TestCase):
    def test_prefix_proxy_preserves_original_url(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            for host in ("github.com", "api.github.com", "raw.githubusercontent.com"):
                url = f"https://{host}/owner/repo/path?q=1"
                self.assertEqual(
                    resolve_download_url(url, "https://proxy.example/{url}"),
                    "https://proxy.example/" + url,
                )

    def test_resolves_github_release_through_mirror(self) -> None:
        url = "https://github.com/owner/repository/releases/download/v1/font.ttf"

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                resolve_download_url(url, "github.example.com"),
                "https://github.example.com/owner/repository/releases/download/v1/font.ttf",
            )

    def test_resolves_github_raw_url_through_mirror(self) -> None:
        url = "https://raw.githubusercontent.com/owner/repository/v1/font.ttf"

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                resolve_download_url(url, "github.example.com"),
                "https://github.example.com/owner/repository/raw/v1/font.ttf",
            )

    def test_normalizes_github_raw_url_without_mirror(self) -> None:
        url = "https://raw.githubusercontent.com/owner/repository/v1/font.ttf"

        with patch.dict(os.environ, {}, clear=True):
            resolved = resolve_download_url(url)

        self.assertEqual(
            resolved,
            "https://github.com/owner/repository/raw/v1/font.ttf",
        )

    def test_leaves_non_github_url_unchanged(self) -> None:
        url = "https://example.com/font.ttf"

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_download_url(url, "github.example.com"), url)

    def test_preserves_mirror_path_prefix(self) -> None:
        url = "https://github.com/owner/repository/releases/download/v1/font.ttf"

        with patch.dict(os.environ, {}, clear=True):
            resolved = resolve_download_url(
                url,
                "github.example.com/github.com",
            )

        self.assertEqual(
            resolved,
            "https://github.example.com/github.com/owner/repository/releases/download/v1/font.ttf",
        )

    def test_environment_mirror_overrides_configured_mirror(self) -> None:
        url = "https://github.com/owner/repository/releases/download/v1/font.ttf"

        with patch.dict(os.environ, {"GITHUB": "env.example.com"}):
            resolved = resolve_download_url(url, "config.example.com")

        self.assertEqual(
            resolved,
            "https://env.example.com/owner/repository/releases/download/v1/font.ttf",
        )

    def test_reads_task_mirror_from_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(
                json.dumps({"github_mirror": "config.example.com"}),
                encoding="utf-8",
            )

            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(
                    github_mirror_from_config(config_path),
                    "config.example.com",
                )


class CachedDownloadTest(unittest.TestCase):
    def test_missing_file_without_url_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "font.ttf"

            with self.assertRaisesRegex(FileNotFoundError, "font not found"):
                resolve_cached_download("font", target, None)

    def test_manual_local_file_without_url_reuses_without_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "font.ttf"
            target.write_bytes(b"local-font")

            resolved = resolve_cached_download("font", target, None)
            self.assertEqual(resolved, target)
            self.assertEqual(target.read_bytes(), b"local-font")

    def test_hot_reuse_binds_url_and_refetches_on_url_change_or_legacy_cache(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "font.ttf"
            payloads = {
                "https://example.com/v1.ttf": b"v1-bytes",
                "https://example.com/v2.ttf": b"v2-bytes",
            }
            calls: list[str] = []

            def fake_download(url: str, dest: Path, _mirror: str) -> None:
                calls.append(url)
                dest.write_bytes(payloads[url])

            # Legacy cached file with no identity metadata must not be trusted.
            target.write_bytes(b"legacy-unverified")
            with patch(
                "scripts.utils.downloads.download_file", side_effect=fake_download
            ):
                v1 = resolve_cached_download(
                    "font", target, "https://example.com/v1.ttf"
                )
                self.assertEqual(v1.read_bytes(), b"v1-bytes")
                self.assertEqual(calls, ["https://example.com/v1.ttf"])

                # Identical parameters hit hot cache without network.
                resolve_cached_download("font", target, "https://example.com/v1.ttf")
                self.assertEqual(calls, ["https://example.com/v1.ttf"])

                # Changing URL must re-fetch.
                v2 = resolve_cached_download(
                    "font", target, "https://example.com/v2.ttf"
                )
                self.assertEqual(v2.read_bytes(), b"v2-bytes")
                self.assertEqual(v1.read_bytes(), b"v1-bytes")
                self.assertEqual(target.read_bytes(), b"legacy-unverified")
                self.assertEqual(
                    calls,
                    ["https://example.com/v1.ttf", "https://example.com/v2.ttf"],
                )

    def test_corrupt_cache_refetches_without_claiming_unverified_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "font.ttf"
            url = "https://example.org/font.ttf"

            def fetch(_url, path, _mirror):
                path.write_bytes(b"source")

            with patch(
                "scripts.utils.downloads.download_file", side_effect=fetch
            ) as download:
                cached = resolve_cached_download("font", target, url)
                cached.write_bytes(b"broken")
                self.assertEqual(
                    resolve_cached_download("font", target, url).read_bytes(), b"source"
                )
                self.assertEqual(download.call_count, 2)

    def test_invalid_cached_zip_is_refetched_without_stale_members(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "base.zip"
            output = root / "fonts"
            first = root / "first.zip"
            second = root / "second.zip"
            with ZipFile(first, "w") as archive:
                archive.writestr("old.ttf", b"old")
            with ZipFile(second, "w") as archive:
                archive.writestr("new.ttf", b"new")
            calls = iter((first.read_bytes(), second.read_bytes()))

            def fetch(_url: str, path: Path, _mirror: str) -> None:
                path.write_bytes(next(calls))

            def validate(path: Path) -> None:
                if not (path / "new.ttf").is_file() or len(list(path.iterdir())) != 1:
                    raise ValueError("unexpected extracted member")

            with patch(
                "scripts.utils.downloads.download_file", side_effect=fetch
            ) as download:
                self.assertTrue(
                    download_zip_and_extract(
                        "base",
                        "https://example.com/base.zip",
                        target,
                        output,
                    )
                )
                self.assertTrue((output / "old.ttf").is_file())
                self.assertTrue(
                    download_zip_and_extract(
                        "base",
                        "https://example.com/base.zip",
                        target,
                        output,
                        validate_output=lambda extracted, _archive: validate(extracted),
                    )
                )
                self.assertEqual(download.call_count, 2)
            self.assertEqual((output / "new.ttf").read_bytes(), b"new")
            self.assertFalse((output / "old.ttf").exists())

    def test_7z_cache_binds_archive_member_and_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_src = root / "src.7z"
            (root / "a.ttf").write_bytes(b"member-a")
            (root / "b.ttf").write_bytes(b"member-b")
            with py7zr.SevenZipFile(archive_src, "w") as zf:
                zf.write(root / "a.ttf", arcname="fonts/a.ttf")
                zf.write(root / "b.ttf", arcname="fonts/b.ttf")
            archive_bytes = archive_src.read_bytes()

            target = root / "out" / "font.ttf"
            calls: list[str] = []

            def fake_download(url: str, dest: Path, _mirror: str) -> None:
                calls.append(url)
                dest.write_bytes(archive_bytes)

            url = "https://example.com/fonts.7z"
            with patch(
                "scripts.utils.downloads.download_file", side_effect=fake_download
            ):
                a = resolve_cached_download(
                    "font", target, url, path_in_archive="fonts/a.ttf"
                )
                self.assertEqual(a.read_bytes(), b"member-a")
                self.assertEqual(len(calls), 1)

                # Same URL + same member + matching digest -> no network.
                digest_a = hash_file(a)
                resolve_cached_download(
                    "font",
                    target,
                    url,
                    path_in_archive="fonts/a.ttf",
                    expected_sha256=digest_a,
                )
                self.assertEqual(len(calls), 1)

                # Different archive member -> must re-fetch.
                b = resolve_cached_download(
                    "font", target, url, path_in_archive="fonts/b.ttf"
                )
                self.assertEqual(b.read_bytes(), b"member-b")
                self.assertEqual(a.read_bytes(), b"member-a")
                self.assertEqual(len(calls), 2)

                # Missing member fails atomically and never masks old file as new member.
                with self.assertRaises(ArchiveMemberNotFoundError):
                    resolve_cached_download(
                        "font", target, url, path_in_archive="fonts/missing.ttf"
                    )
                self.assertEqual(b.read_bytes(), b"member-b")
                self.assertEqual(a.read_bytes(), b"member-a")
                self.assertEqual(len(calls), 3)

    def test_failed_refetch_never_treats_old_file_as_new_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "font.ttf"

            def first_download(_url: str, dest: Path, _mirror: str) -> None:
                dest.write_bytes(b"v1-data")

            def failing_download(_url: str, _dest: Path, _mirror: str) -> None:
                raise OSError("network down")

            with patch(
                "scripts.utils.downloads.download_file", side_effect=first_download
            ):
                first = resolve_cached_download(
                    "font", target, "https://example.com/v1.ttf"
                )

            with (
                patch(
                    "scripts.utils.downloads.download_file",
                    side_effect=failing_download,
                ) as failed_fetch,
                self.assertRaises(DownloadError),
            ):
                resolve_cached_download("font", target, "https://example.com/v2.ttf")
            self.assertEqual(failed_fetch.call_count, 1)
            self.assertEqual(first.read_bytes(), b"v1-data")

            # Retrying v2 must still attempt to fetch rather than reusing v1.
            with (
                patch(
                    "scripts.utils.downloads.download_file",
                    side_effect=failing_download,
                ) as retry_fetch,
                self.assertRaises(DownloadError),
            ):
                resolve_cached_download("font", target, "https://example.com/v2.ttf")
            self.assertEqual(retry_fetch.call_count, 1)

    def test_zip_with_bad_member_crc_is_not_cached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = root / "original.zip"
            with ZipFile(good, "w") as archive:
                archive.writestr("font.ttf", b"unique-font-data")
            data = good.read_bytes()
            # The central directory remains readable, but the first payload
            # fails CRC when extracted.
            variants = iter(
                [data.replace(b"unique-font-data", b"broken-font-data"), data]
            )

            def fetch(_url, path, _mirror):
                path.write_bytes(next(variants))

            args = (
                "font",
                "https://example.org/base.zip",
                root / "base.zip",
                root / "fonts",
            )
            with patch(
                "scripts.utils.downloads.download_file", side_effect=fetch
            ) as download:
                self.assertFalse(download_zip_and_extract(*args))
                self.assertTrue(download_zip_and_extract(*args))
                self.assertEqual(download.call_count, 2)
            self.assertEqual(
                (root / "fonts/font.ttf").read_bytes(), b"unique-font-data"
            )

    def test_download_zip_and_extract_binds_url_rejects_legacy_and_handles_failure(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "base.zip"
            out_dir = root / "extracted"

            def make_zip(path: Path, filename: str, data: bytes) -> None:
                with ZipFile(path, "w") as zf:
                    zf.writestr(filename, data)

            v1_src = root / "v1.zip"
            v2_src = root / "v2.zip"
            make_zip(v1_src, "font.ttf", b"zip-v1")
            make_zip(v2_src, "font.ttf", b"zip-v2")

            # Legacy cached ZIP without identity metadata must be re-fetched when url is set.
            make_zip(zip_path, "font.ttf", b"legacy-zip")
            calls: list[str] = []

            def fake_download(url: str, dest: Path, _mirror: str) -> None:
                calls.append(url)
                if url.endswith("v1.zip"):
                    dest.write_bytes(v1_src.read_bytes())
                elif url.endswith("v2.zip"):
                    dest.write_bytes(v2_src.read_bytes())
                else:
                    raise OSError("network error")

            with patch(
                "scripts.utils.downloads.download_file", side_effect=fake_download
            ):
                self.assertTrue(
                    download_zip_and_extract(
                        "base", "https://example.com/v1.zip", zip_path, out_dir
                    )
                )
                self.assertEqual((out_dir / "font.ttf").read_bytes(), b"zip-v1")
                self.assertEqual(calls, ["https://example.com/v1.zip"])

                # Same URL -> hot reuse without network.
                self.assertTrue(
                    download_zip_and_extract(
                        "base", "https://example.com/v1.zip", zip_path, out_dir
                    )
                )
                self.assertEqual(calls, ["https://example.com/v1.zip"])

                # Failing new URL -> returns False and preserves previous output without
                # treating v1 ZIP as v3.
                self.assertFalse(
                    download_zip_and_extract(
                        "base", "https://example.com/v3.zip", zip_path, out_dir
                    )
                )
                self.assertEqual((out_dir / "font.ttf").read_bytes(), b"zip-v1")
                self.assertEqual(
                    calls,
                    ["https://example.com/v1.zip", "https://example.com/v3.zip"],
                )

                # Changing to valid v2 URL -> re-fetches and atomically replaces output.
                self.assertTrue(
                    download_zip_and_extract(
                        "base", "https://example.com/v2.zip", zip_path, out_dir
                    )
                )
                self.assertEqual((out_dir / "font.ttf").read_bytes(), b"zip-v2")

            # Manual local mode (url=None) still extracts without requiring sidecar.
            local_zip = root / "manual.zip"
            local_out = root / "manual_out"
            make_zip(local_zip, "font.ttf", b"manual-data")
            self.assertTrue(
                download_zip_and_extract(
                    "manual", None, local_zip, local_out, preserve_archive=True
                )
            )
            self.assertEqual((local_out / "font.ttf").read_bytes(), b"manual-data")


class ArchivePathValidationTest(unittest.TestCase):
    def test_accepts_relative_slash_separated_file_path(self) -> None:
        self.assertEqual(
            validate_archive_path("fonts/cjk/font.otf"),
            "fonts/cjk/font.otf",
        )

    def test_rejects_unsafe_or_ambiguous_paths(self) -> None:
        for path in ("", " font.otf", "/font.otf", "C:/font.otf", "a//b", "a/../b"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_archive_path(path)

    def test_zip_validation_rejects_symlinks_and_dot_members(self) -> None:
        import stat
        from zipfile import ZipInfo

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            symlink_zip = root / "symlink.zip"
            with ZipFile(symlink_zip, "w") as archive:
                info = ZipInfo("link.txt")
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, "/etc/passwd")
            self.assertFalse(
                download_zip_and_extract(
                    "symlink", None, symlink_zip, root / "out1", preserve_archive=True
                )
            )

            dot_zip = root / "dot.zip"
            with ZipFile(dot_zip, "w") as archive:
                archive.writestr(".", b"bad")
            self.assertFalse(
                download_zip_and_extract(
                    "dot", None, dot_zip, root / "out2", preserve_archive=True
                )
            )


if __name__ == "__main__":
    unittest.main()
