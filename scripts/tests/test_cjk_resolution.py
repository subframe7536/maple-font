from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fontTools.ttLib import TTLibError

from scripts.cjk.assets import install_files, static_base_dir
from scripts.cjk.builder import CJKBuilder
from scripts.cjk.cache import (
    static_hash_path,
    variable_hash_path,
    write_static_hash,
    write_variable_hash,
)
from scripts.cjk.config import CJKDownloadConfig
from scripts.cjk.instances import StaticFontCache
from scripts.cjk.resolver import CJKBaseResolver
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.tests.pipeline_fixtures import make_font_config, make_runtime_context
from scripts.tests.test_build_resolver import (
    make_entry,
    write_real_variable_fonts,
    write_static_fonts,
)


class CJKResolutionTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.entry = make_entry(self.root)
        self.config = self.entry.build_config
        self.font = make_font_config()
        self.font.cjk.entries = [self.entry]
        self.runtime = make_runtime_context(self.root)
        self.pipeline = MapleBuildPipeline(self.font, self.runtime)
        self.resolver = CJKBaseResolver(
            self.runtime, self.font, cache=self.pipeline.cache
        )
        self.directory = static_base_dir(self.config)
        self.prefix = self.config.naming.static_file_prefix

    def test_official_base_rejects_corruption_with_preserved_time(self) -> None:
        regular, _ = write_real_variable_fonts(self.config)
        write_variable_hash(self.config)
        self.resolver.resolve_variable_base(self.entry)
        self.pipeline.write_cache_record()
        saved = regular.stat().st_mtime_ns
        regular.write_bytes(b"x")
        os.utime(regular, ns=(saved, saved))
        cache = MapleBuildPipeline(self.font, self.runtime).cache
        self.assertFalse(
            CJKBaseResolver(self.runtime, self.font, cache=cache)._local(self.entry)
        )

    def test_adopt_verified_directory_and_reuse_subsets(self) -> None:
        write_static_fonts(self.directory, self.prefix, ["Regular", "Bold"])
        write_static_hash(self.config, self.directory)
        with patch.object(
            self.resolver.archive_store,
            "install_static_base",
            side_effect=AssertionError,
        ):
            self.resolver.resolve_static_base(self.entry, ["Regular"])
        self.pipeline.write_cache_record()
        cache = MapleBuildPipeline(self.font, self.runtime).cache
        self.assertTrue(cache.cjk_base(self.entry, ["Bold"]))
        before = cache.stage_cache_identity("cn-static")
        static_hash_path(self.config).write_text("0" * 64)
        self.assertNotEqual(before, cache.stage_cache_identity("cn-static"))
        self.assertFalse(cache.cjk_base(self.entry, ["Regular"]))

    def test_local_variable_before_network_and_incremental_styles(self) -> None:
        write_real_variable_fonts(self.config)
        write_variable_hash(self.config)
        digest = variable_hash_path(self.config).read_bytes()
        static_hash_path(self.config).write_text("0" * 64)
        with (
            patch.object(
                self.resolver.archive_store, "install_static_base", return_value=False
            ) as archive,
            patch.object(
                self.resolver,
                "_instantiate_static_from_variable",
                side_effect=lambda _, styles: write_static_fonts(
                    self.directory, self.prefix, styles
                ),
            ) as build,
        ):
            self.resolver.resolve_static_base(self.entry, ["Regular"])
            self.resolver.resolve_static_base(self.entry, ["Regular", "Bold"])
            self.assertEqual(build.call_args.args[1], ["Bold"])
            self.assertTrue(
                all(not call.kwargs["remote"] for call in archive.call_args_list)
            )
        self.assertEqual(variable_hash_path(self.config).read_bytes(), digest)
        self.assertEqual(static_hash_path(self.config).read_text(), "0" * 64)
        self.assertTrue(self.pipeline.cache.cjk_base(self.entry, ["Regular"]))

    def test_no_cache_verifies_assets_but_clean_cache_forces_rebuild(self) -> None:
        write_real_variable_fonts(self.config)
        write_variable_hash(self.config)
        self.font.behavior.cache = False
        cache = MapleBuildPipeline(self.font, self.runtime).cache
        resolver = CJKBaseResolver(self.runtime, self.font, cache=cache)
        with (
            patch.object(
                resolver.archive_store,
                "ensure_variable_base",
                side_effect=AssertionError,
            ),
            patch("scripts.cjk.resolver.build_cjk_fonts") as build,
        ):
            resolver.resolve_variable_base(self.entry)
            build.assert_not_called()
            self.entry.common_options.clean_cache = True
            fresh = CJKBaseResolver(
                self.runtime,
                self.font,
                cache=MapleBuildPipeline(self.font, self.runtime).cache,
            )
            fresh.resolve_variable_base(self.entry)
            build.assert_called_once()
            self.assertFalse(build.call_args.kwargs["publish"])

    def test_pair_install_rolls_back_second_failure(self) -> None:
        staged = self.root / "new"
        staged.mkdir()
        targets = [self.root / name for name in ("regular.ttf", "italic.ttf")]
        for p in targets:
            p.write_bytes(b"old")
            (staged / p.name).write_bytes(b"new")
        original = Path.replace

        def swap(path, destination):
            if path == staged / "italic.ttf":
                raise OSError("interrupted")
            return original(path, destination)

        with patch.object(Path, "replace", swap), self.assertRaises(OSError):
            install_files(staged, targets)
        self.assertEqual([p.read_bytes() for p in targets], [b"old", b"old"])

    def test_incomplete_archive_preserves_existing_directory(self) -> None:
        write_static_fonts(self.directory, self.prefix, ["Regular"])
        write_static_hash(self.config, self.directory)
        archive = self.config.output.dir / self.config.output.archive_name
        with ZipFile(archive, "w") as output:
            for font in self.directory.glob("*.ttf"):
                output.write(font, font.name)
        write_static_fonts(self.directory, self.prefix, ["Bold"])
        with patch("scripts.cjk.assets.Path.cwd", return_value=self.root):
            self.assertFalse(
                self.resolver.archive_store.install_static_base(
                    "cn", self.config, styles=["Bold"], remote=False
                )
            )
        self.assertTrue((self.directory / f"{self.prefix}-Bold.ttf").exists())

    def test_failed_remote_archives_fall_back_to_source_without_publishing(
        self,
    ) -> None:
        self.config.output.dir.mkdir(parents=True)
        static_hash_path(self.config).write_text("0" * 64)
        variable_hash_path(self.config).write_text("1" * 64)
        with (
            patch("scripts.cjk.assets.Path.cwd", return_value=self.root),
            patch(
                "scripts.utils.downloads.download_file", side_effect=OSError("offline")
            ) as download,
            patch(
                "scripts.cjk.resolver.build_cjk_fonts",
                side_effect=lambda config, *_args, **_kwargs: write_real_variable_fonts(
                    config
                ),
            ) as build,
            patch.object(
                self.resolver,
                "_instantiate_static_from_variable",
                side_effect=lambda _, styles: write_static_fonts(
                    self.directory, self.prefix, styles
                ),
            ),
        ):
            result = self.resolver.resolve_static_base(self.entry, ["Regular"])
        self.assertEqual(result.source_kind, "source-rebuild")
        self.assertEqual(
            [call.args[0].split("/")[-1] for call in download.call_args_list],
            ["cn-base-variable.zip", "cn-base-static.zip"],
        )
        self.assertFalse(build.call_args.kwargs["publish"])

    def test_worker_reloads_replaced_font(self) -> None:
        self.addCleanup(StaticFontCache.clear)
        regular, italic = write_real_variable_fonts(self.config)
        first = StaticFontCache.get(str(regular))
        self.assertIs(first, StaticFontCache.get(str(regular)))
        italic.replace(regular)
        self.assertIsNot(first, StaticFontCache.get(str(regular)))

    def test_source_marker_detects_valid_replacement_and_reuses_download(self) -> None:
        source = replace(
            self.config.source,
            download=CJKDownloadConfig("https://example.org/font.ttf"),
        )
        builder = CJKBuilder(replace(self.config, source=source), self.font)
        regular, _ = write_real_variable_fonts(self.config)
        content = regular.read_bytes()
        path = Path(source.path)
        path.write_bytes(content)
        with patch(
            "scripts.cjk.builder.runner.resolve_cached_download",
            side_effect=lambda _, staged, *_args, **_kwargs: staged.write_bytes(
                content
            ),
        ) as fetch:
            builder._resolve_source()
            builder._resolve_source()
            fetch.assert_not_called()
            path.write_bytes(content + b"changed")
            builder._resolve_source()
            builder._resolve_source()
            fetch.assert_called_once()
            self.assertEqual(path.read_bytes(), content)

    def test_invalid_download_preserves_previous_source(self) -> None:
        source = replace(
            self.config.source,
            download=CJKDownloadConfig("https://example.org/font.ttf"),
        )
        builder = CJKBuilder(replace(self.config, source=source), self.font)
        regular, _ = write_real_variable_fonts(self.config)
        with patch(
            "scripts.cjk.builder.runner.resolve_cached_download",
            side_effect=lambda _, path, *_args, **_kwargs: path.write_bytes(
                regular.read_bytes()
            ),
        ):
            builder._resolve_source()
        changed = replace(
            source, download=CJKDownloadConfig("https://example.org/v2.ttf")
        )
        second = CJKBuilder(replace(self.config, source=changed), self.font)
        with (
            patch(
                "scripts.cjk.builder.runner.resolve_cached_download",
                side_effect=lambda _, path, *_args, **_kwargs: path.write_bytes(
                    b"invalid"
                ),
            ),
            self.assertRaises(TTLibError),
        ):
            second._resolve_source()
        self.assertEqual(Path(source.path).read_bytes(), regular.read_bytes())
