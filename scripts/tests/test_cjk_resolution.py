from __future__ import annotations

import argparse
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event
from typing import Literal
from unittest.mock import patch
from zipfile import ZipFile

from fontTools.ttLib import TTLibError
from fontTools.ttLib.tables._f_v_a_r import NamedInstance

from scripts.cjk.assets import install_files, static_base_dir
from scripts.cjk.builder import CJKBuilder
from scripts.cjk.cache import (
    static_hash_path,
    variable_hash_path,
    write_static_hash,
    write_variable_hash,
)
from scripts.cjk.cli import apply_cli_overrides
from scripts.cjk.config import CJKDownloadConfig
from scripts.cjk.instances import StaticFontCache
from scripts.cjk.resolver import CJKBaseResolver
from scripts.pipeline.cache.manifest import read_cache_record
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.tests.cjk_font_fixtures import build_test_font
from scripts.tests.pipeline_fixtures import (
    make_font_config,
    make_runtime_context,
    write_cjk_profile_outputs,
)
from scripts.tests.test_build_resolver import (
    make_entry,
    write_real_variable_fonts,
    write_static_fonts,
)
from scripts.utils.errors import DownloadError
from scripts.utils.hashing import hash_file
from scripts.utils.process import SynchronousExecutor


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

    def test_remote_static_then_local_variable_and_incremental_styles(self) -> None:
        write_real_variable_fonts(self.config)
        write_variable_hash(self.config)
        digest = variable_hash_path(self.config).read_bytes()
        static_hash_path(self.config).write_text("0" * 64)
        with (
            patch.object(
                self.resolver.archive_store, "install_static_base", return_value=False
            ) as archive,
            patch(
                "scripts.cjk.resolver.instantiate_cjk_static_from_variable",
                side_effect=lambda *_, required_styles, **__: write_static_fonts(
                    self.directory, self.prefix, required_styles
                ),
            ) as build,
        ):
            self.resolver.resolve_static_base(self.entry, ["Regular"])
            self.resolver.resolve_static_base(self.entry, ["Regular", "Bold"])
            self.assertEqual(build.call_args.kwargs["required_styles"], ["Bold"])
            self.assertEqual(
                [call.kwargs["remote"] for call in archive.call_args_list],
                [False, True] * 2,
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
            patch(
                "scripts.cjk.resolver.instantiate_cjk_static_from_variable",
                side_effect=lambda *_, required_styles, **__: write_static_fonts(
                    self.directory, self.prefix, required_styles
                ),
            ),
        ):
            result = self.resolver.resolve_static_base(self.entry, ["Regular"])
        self.assertEqual(result.source_kind, "source-rebuild")
        self.assertEqual(
            [call.args[0].split("/")[-1] for call in download.call_args_list],
            ["cn-base-static.zip", "cn-base-variable.zip"],
        )
        self.assertFalse(build.call_args.kwargs["publish"])

    def test_worker_reloads_replaced_font(self) -> None:
        self.addCleanup(StaticFontCache.clear)
        regular, italic = write_real_variable_fonts(self.config)
        first = StaticFontCache.get(str(regular))
        self.assertIs(first, StaticFontCache.get(str(regular)))
        italic.replace(regular)
        self.assertIsNot(first, StaticFontCache.get(str(regular)))

    def test_managed_sources_keep_distinct_bytes_for_concurrent_builds(self) -> None:
        regular, italic = write_real_variable_fonts(self.config)
        source = self.config.source
        source.path.write_bytes(regular.read_bytes() + b"unmarked")
        urls = ["https://example.org/a.ttf", "https://example.org/b.ttf"]
        fonts = {urls[0]: regular.read_bytes(), urls[1]: italic.read_bytes() + b"other"}
        rendezvous = Barrier(2)

        def fetch(url, staged, _mirror):
            staged.write_bytes(fonts[url])
            rendezvous.wait(timeout=10)

        builders = [
            CJKBuilder(
                replace(
                    self.config, source=replace(source, download=CJKDownloadConfig(url))
                ),
                self.font,
            )
            for url in urls
        ]
        with patch(
            "scripts.utils.downloads.download_file", side_effect=fetch
        ) as download:
            with ThreadPoolExecutor(2) as pool:
                paths = list(
                    pool.map(lambda builder: builder._resolve_source(), builders)
                )
            for builder, path, url in zip(builders, paths, urls, strict=True):
                self.assertEqual(builder._resolve_source(), path)
                self.assertEqual(path.read_bytes(), fonts[url])
            self.assertEqual(download.call_count, 2)
        self.assertNotEqual(paths[0], paths[1])
        self.assertEqual(source.path.read_bytes(), regular.read_bytes() + b"unmarked")

    def test_cjk_records_use_the_download_consumed_by_the_builder(self) -> None:
        for mode in ("static", "variable"):
            with self.subTest(mode=mode):
                self._assert_cjk_records_use_download(mode)

    def _assert_cjk_records_use_download(
        self, mode: Literal["static", "variable"]
    ) -> None:
        root = self.root / mode
        entry = make_entry(root, locale_name="HK", preset_id=None)
        config = entry.build_config
        feature = root / "feature.ttf"
        source_a = root / "a.ttf"
        source_b = root / "b.ttf"
        with build_test_font(
            feature, cmap={0x0041: "box"}, variable=True
        ) as feature_font:
            instance = NamedInstance()
            instance.subfamilyNameID = 2
            instance.coordinates = {"wght": 400}
            feature_font["fvar"].instances = [instance]
            feature_font.save(feature)
        build_test_font(source_a, cjk_width=420, variable=True).close()
        build_test_font(source_b, cjk_width=550, variable=True).close()
        entry.build_config = config = replace(
            config,
            source=replace(
                config.source,
                download=CJKDownloadConfig("https://example.org/mutable.ttf"),
            ),
            feature_font_path=feature,
            temp_dir=root / "temp",
        )
        font = make_font_config()
        font.behavior.cache = True
        font.behavior.cjk_output_format = mode
        font.cjk.entries = [entry]
        runtime = make_runtime_context(root)
        pipeline = MapleBuildPipeline(font, runtime)
        resolver = CJKBaseResolver(
            runtime, font, SynchronousExecutor(), cache=pipeline.cache
        )
        stage = f"hk-{mode}"
        concurrent_fetches = Barrier(2)
        publish_second = Event()

        def fetch(_url, path, mirror):
            first = mirror == runtime.effective_github_mirror
            path.write_bytes((source_a if first else source_b).read_bytes())
            concurrent_fetches.wait(timeout=10)
            if not first:
                self.assertTrue(publish_second.wait(timeout=10))

        original_build = CJKBuilder._build_regular_variable_font

        def build(builder, source_path):
            self.assertEqual(source_path.read_bytes(), source_a.read_bytes())
            if mode == "static":
                # The URL changes before either base can be recorded.
                publish_second.set()
                other.result(timeout=10)
            return original_build(builder, source_path)

        with (
            patch("scripts.utils.downloads.download_file", side_effect=fetch),
            patch.object(CJKBuilder, "_build_regular_variable_font", build),
            ThreadPoolExecutor(1) as pool,
        ):
            other = pool.submit(
                CJKBuilder(
                    config, font, github_mirror="mirror.example.org"
                )._resolve_source
            )
            if mode == "static":
                resolver.resolve_static_base(entry, ["Regular"])
            else:
                resolver.resolve_variable_base(entry)
                # The URL changes after the base was recorded, before
                # recording the downstream output.
                publish_second.set()
            self.assertEqual(
                other.result(timeout=10).read_bytes(), source_b.read_bytes()
            )

        write_cjk_profile_outputs(pipeline, {"HK"})
        paths = pipeline.session.cjk_paths("HK")
        pipeline.cache.mark_stage_rebuilt(stage, paths)
        pipeline.write_cache_record()
        record = read_cache_record(Path(runtime.output_root))
        fresh = MapleBuildPipeline(font, runtime)
        self.assertFalse(fresh.session.validate_stage(stage))
        if mode == "static":
            self.assertFalse(fresh.cache.cjk_base(entry, ["Regular"]))
        self.assertFalse(fresh.cache.cjk_base(entry))
        self.assertIsNotNone(record)
        assert record is not None
        stages = record["stages"]
        digest = hash_file(source_a)
        base = f"{stage}-base"
        self.assertEqual(stages["hk-variable-base"]["key"]["inputs"]["source"], digest)
        self.assertEqual(stages[base]["key"]["inputs"]["source"], digest)
        self.assertEqual(
            stages[stage]["key"]["dependencies"][base], stages[base]["key"]
        )

    def test_cli_weight_override_reads_the_managed_source(self) -> None:
        regular, _ = write_real_variable_fonts(self.config)
        source = replace(
            self.config.source,
            download=CJKDownloadConfig("https://example.org/axis.ttf"),
        )
        source.path.write_bytes(b"unrelated local bytes")

        def fetch(_url, path, mirror):
            self.assertEqual(mirror, "mirror.example.org")
            path.write_bytes(regular.read_bytes())

        with patch(
            "scripts.utils.downloads.download_file", side_effect=fetch
        ) as download:
            config = apply_cli_overrides(
                replace(self.config, source=source),
                argparse.Namespace(wght_regular=475),
                github_mirror="mirror.example.org",
            )
            self.assertEqual(config.source.masters[400]["wght"], 475)
            self.assertEqual(
                CJKBuilder(config, self.font)._resolve_source().read_bytes(),
                regular.read_bytes(),
            )
            download.assert_called_once()

    def test_manual_and_pinned_local_sources_are_reusable(self) -> None:
        regular, _ = write_real_variable_fonts(self.config)
        source = self.config.source
        source.path.write_bytes(regular.read_bytes())
        manual = CJKBuilder(
            replace(self.config, source=replace(source, download=None)), self.font
        )
        self.assertEqual(manual._resolve_source(), source.path)
        pin = CJKDownloadConfig(
            "https://example.org/font.ttf", sha256=hash_file(regular)
        )
        builder = CJKBuilder(
            replace(self.config, source=replace(source, download=pin)), self.font
        )
        with patch("scripts.utils.downloads.download_file", side_effect=AssertionError):
            resolved = builder._resolve_source()
            self.assertNotEqual(resolved, source.path)
            source.path.write_bytes(b"replaced")
            self.assertEqual(
                builder._resolve_source().read_bytes(), regular.read_bytes()
            )

    def test_invalid_download_does_not_replace_known_good_input(self) -> None:
        regular, _ = write_real_variable_fonts(self.config)

        def builder(url, digest=None):
            source = replace(
                self.config.source, download=CJKDownloadConfig(url, sha256=digest)
            )
            return CJKBuilder(replace(self.config, source=source), self.font)

        def fetch(url, path, _mirror):
            path.write_bytes(
                regular.read_bytes() if url.endswith("good") else b"invalid"
            )

        with patch("scripts.utils.downloads.download_file", side_effect=fetch):
            cached = builder("https://example.org/good")._resolve_source()
            with self.assertRaises(TTLibError):
                builder("https://example.org/invalid")._resolve_source()
            with self.assertRaisesRegex(DownloadError, "Checksum mismatch"):
                builder(
                    "https://example.org/pinned", hash_file(regular)
                )._resolve_source()
            self.assertEqual(cached.read_bytes(), regular.read_bytes())
