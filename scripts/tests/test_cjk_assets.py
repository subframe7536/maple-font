from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.cjk.assets import CJKBaseArchiveStore
from scripts.cjk.cache import (
    has_valid_variable_base,
    static_hash_path,
    variable_paths,
    write_variable_hash,
)
from scripts.cjk.config import CJKBuildConfig, CJKOutputConfig, CJKSourceConfig
from scripts.config.base import CJKCommonBuildOptions, ResolvedCJKBuildEntry
from scripts.tests.cjk_font_fixtures import build_test_font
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

    def test_project_root_archive_replaces_invalid_static_directory(self) -> None:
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
                self.assertTrue(store.install_static_base("cn", config, remote=False))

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

            with patch("scripts.cjk.assets.Path.cwd", return_value=root):
                self.assertFalse(store.install_static_base("cn", config, remote=False))

            self.assertEqual(stale_font.read_bytes(), b"stale")
            self.assertTrue(archive.is_file())

    def test_quarantines_outdated_managed_static_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            config.output.dir.mkdir(parents=True)
            archive = config.output.dir / config.output.archive_name
            with ZipFile(archive, "w") as zf:
                zf.writestr("MapleMonoCN-Regular.ttf", b"old")
            static_hash_path(config).write_text("0" * 64, encoding="utf-8")
            store = CJKBaseArchiveStore("github.com")
            with patch("scripts.cjk.assets.Path.cwd", return_value=root):
                self.assertFalse(store.install_static_base("cn", config, remote=False))
            self.assertFalse(archive.exists())
            self.assertTrue(archive.with_suffix(".stale.zip").is_file())

    def test_variable_base_reuses_archive_from_project_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            config.output.dir.mkdir(parents=True)
            archive = root / config.output.variable_archive_name
            paths = variable_paths(config)
            for path in paths:
                build_test_font(path, variable=True).close()
            write_variable_hash(config)
            with ZipFile(archive, "w") as zf:
                for path in paths:
                    zf.write(path, path.name)
                    path.unlink()
            entry = ResolvedCJKBuildEntry(
                entry_id="cn",
                locale_name="CN",
                build_config=config,
                common_options=CJKCommonBuildOptions(),
                is_builtin=True,
                preset_id="cn",
            )
            store = CJKBaseArchiveStore("github.com")

            with patch("scripts.cjk.assets.Path.cwd", return_value=root):
                self.assertTrue(store.ensure_variable_base(entry, remote=False))

            self.assertTrue(has_valid_variable_base(config))

    def test_build_static_fonts_prunes_stale_ttfs_on_full_rebuild(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        from scripts.cjk.assets import static_base_dir
        from scripts.cjk.builder.static import build_static_fonts
        from scripts.config.base import ResolvedConfig

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.make_config(root)
            static_dir = static_base_dir(config)
            static_dir.mkdir(parents=True)
            stale_font = static_dir / "MapleMonoCN-Stale.ttf"
            stale_font.write_bytes(b"stale")
            font_config = ResolvedConfig()

            def fake_generate(
                _cfg,
                _fc,
                _exec,
                _req,
                staged: Path,
                _var_names,
            ) -> None:
                (staged / "MapleMonoCN-Regular.ttf").write_bytes(b"fresh")

            with (
                patch(
                    "scripts.cjk.builder.static._generate_instances",
                    side_effect=fake_generate,
                ),
                ThreadPoolExecutor(max_workers=1) as executor,
            ):
                result_dir = build_static_fonts(
                    config, font_config, executor, required_styles=None
                )

            self.assertEqual(result_dir, static_dir)
            self.assertFalse(stale_font.exists())
            self.assertEqual(
                (static_dir / "MapleMonoCN-Regular.ttf").read_bytes(), b"fresh"
            )


if __name__ == "__main__":
    unittest.main()
