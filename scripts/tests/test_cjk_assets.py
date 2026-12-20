from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.cjk.assets import CJKBaseArchiveStore
from scripts.cjk.cache import static_hash_path
from scripts.cjk.config import CJKBuildConfig, CJKOutputConfig, CJKSourceConfig
from scripts.config.base import CJKCommonBuildOptions, ResolvedCJKBuildEntry
from scripts.utils.downloads import download_zip_and_extract
from scripts.utils.hashing import hash_directory


class CJKBaseArchiveStoreTest(unittest.TestCase):
    def make_config(self, root: Path) -> CJKBuildConfig:
        return CJKBuildConfig(
            source=CJKSourceConfig(
                path=root / "source.ttf",
                masters={
                    100: {"wght": 100},
                    400: {"wght": 400},
                    800: {"wght": 800},
                },
            ),
            locale_name="CN",
            output=CJKOutputConfig(
                dir=root / "sources" / "cjk" / "cn",
                static_hash="static-cn.sha256",
                archive_name="cn-base-static.zip",
                variable_hash="variable-cn.sha256",
                variable_archive_name="cn-base-variable.zip",
            ),
        )

    def test_static_base_reuses_archive_from_project_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            archive = root / config.output.archive_name
            archive.write_bytes(b"local archive")
            store = CJKBaseArchiveStore("github.com")

            with (
                patch("scripts.cjk.assets.Path.cwd", return_value=root),
                patch.object(
                    store, "_install_local_archive", return_value=True
                ) as local,
                patch.object(store, "_install_static_archive") as remote,
            ):
                self.assertTrue(store.install_static_base("cn", config))

            self.assertEqual(local.call_args.args[0], archive)
            remote.assert_not_called()

    def test_static_base_replaces_existing_invalid_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            output_dir = config.output.dir / config.output.static_dir
            output_dir.mkdir(parents=True)
            stale_font = output_dir / "MapleMonoCN-Stale.ttf"
            stale_font.write_bytes(b"stale")

            with tempfile.TemporaryDirectory() as stage_tmp:
                stage_dir = Path(stage_tmp)
                new_font = stage_dir / "MapleMonoCN-Regular.ttf"
                new_font.write_bytes(b"fresh-font-data")
                expected_hash = hash_directory(stage_dir)
                archive = root / config.output.archive_name
                with ZipFile(archive, "w") as zf:
                    zf.write(new_font, arcname=new_font.name)

            static_hash_path(config).write_text(f"{expected_hash}\n", encoding="utf-8")
            store = CJKBaseArchiveStore("github.com")

            with patch("scripts.cjk.assets.Path.cwd", return_value=root):
                self.assertTrue(store.install_static_base("cn", config))

            self.assertFalse(stale_font.exists())
            self.assertEqual(
                (output_dir / "MapleMonoCN-Regular.ttf").read_bytes(),
                b"fresh-font-data",
            )

    def test_static_base_preserves_existing_directory_on_invalid_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            output_dir = config.output.dir / config.output.static_dir
            output_dir.mkdir(parents=True)
            stale_font = output_dir / "MapleMonoCN-Stale.ttf"
            stale_font.write_bytes(b"stale")

            archive = root / config.output.archive_name
            with ZipFile(archive, "w") as zf:
                zf.writestr("MapleMonoCN-Regular.ttf", b"bad-data")
            static_hash_path(config).write_text("0" * 64 + "\n", encoding="utf-8")
            store = CJKBaseArchiveStore("github.com")

            def fake_download(
                name, url, zip_path, extract_dir, github_mirror, **kwargs
            ):
                if url is not None:
                    return False
                return download_zip_and_extract(
                    name,
                    url,
                    zip_path,
                    extract_dir,
                    github_mirror=github_mirror,
                    **kwargs,
                )

            with (
                patch("scripts.cjk.assets.Path.cwd", return_value=root),
                patch(
                    "scripts.cjk.assets.download_zip_and_extract",
                    side_effect=fake_download,
                ),
            ):
                self.assertFalse(store.install_static_base("cn", config))

            self.assertEqual(stale_font.read_bytes(), b"stale")

    def test_variable_base_reuses_archive_from_project_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            config.output.dir.mkdir(parents=True)
            config.output.dir.joinpath(config.output.variable_hash).write_text(
                "0" * 64, encoding="utf-8"
            )
            archive = root / config.output.variable_archive_name
            archive.write_bytes(b"local archive")
            entry = ResolvedCJKBuildEntry(
                entry_id="cn",
                locale_name="CN",
                build_config=config,
                common_options=CJKCommonBuildOptions(),
                is_builtin=True,
                preset_id="cn",
            )
            store = CJKBaseArchiveStore("github.com")

            with (
                patch("scripts.cjk.assets.Path.cwd", return_value=root),
                patch.object(
                    store, "_install_local_archive", return_value=True
                ) as local,
                patch.object(store, "_install_variable_archive") as remote,
            ):
                self.assertTrue(store.ensure_variable_base(entry))

            self.assertEqual(local.call_args.args[0], archive)
            remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
