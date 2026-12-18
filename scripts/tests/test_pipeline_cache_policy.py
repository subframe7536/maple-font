from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, cast

from scripts.cjk.config import CJKBuildConfig, CJKOutputConfig
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.tests.pipeline_fixtures import (
    make_builtin_entry,
    make_custom_entry,
    make_font_config,
    make_runtime_context,
    write_test_font,
)

if TYPE_CHECKING:
    from scripts.config.base import (
        BuildFormatId,
    )


class PipelineCachePolicyTest(unittest.TestCase):
    def test_nested_include_uses_entry_directory(self) -> None:
        from scripts.pipeline.artifacts import fea_tree_times

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            main = root / "main.fea"
            main.write_text("include(sub/a.fea);")
            (root / "sub/a.fea").write_text("include(b.fea);")
            leaf = root / "b.fea"
            leaf.write_text("@Test = [A];")
            before = fea_tree_times(main, root)
            os.utime(leaf, (1000000000, 1000000000))
            self.assertNotEqual(before, fea_tree_times(main, root))

    def test_private_cjk_base_follows_hinting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for hinted in (True, False):
                config = make_font_config()
                config.feature.hinted = hinted
                config.behavior.formats = ["otf"]
                config.cjk.entries = [make_builtin_entry("cn")]
                pipeline = MapleBuildPipeline(config, make_runtime_context(Path(tmp)))
                _, hint, context, _ = pipeline._prepare_execution_plan()
                self.assertEqual(hint, hinted)
                self.assertEqual(
                    context.ttf_base_dir,
                    context.output_ttf_hinted if hinted else context.output_ttf,
                )
                self.assertIn("internal", Path(context.ttf_base_dir).parts)

    def test_cjk_base_change_only_affects_its_locale(self) -> None:
        from dataclasses import replace

        from scripts.cjk.cache import variable_paths

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = make_font_config()
            config.behavior.cjk_output_format = "variable"
            entry = make_builtin_entry("cn")
            build = replace(
                entry.build_config, output=replace(entry.build_config.output, dir=root)
            )
            config.cjk.entries = [
                replace(entry, build_config=build),
                make_builtin_entry("jp"),
            ]
            pipeline = MapleBuildPipeline(config, make_runtime_context(root))
            asset = variable_paths(build)[0]
            asset.write_bytes(b"first")
            cn = pipeline._stage_cache_identity("cn-variable")
            jp = pipeline._stage_cache_identity("jp-variable")
            os.utime(asset, (1000000000, 1000000000))
            self.assertNotEqual(cn, pipeline._stage_cache_identity("cn-variable"))
            self.assertEqual(jp, pipeline._stage_cache_identity("jp-variable"))

    def test_private_ttf_restored_and_archive_excludes_old_outputs(self) -> None:
        from zipfile import ZipFile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context = make_runtime_context(root)
            config = make_font_config()
            config.behavior.formats = ["ttf"]
            config.behavior.debug = True
            pipeline = MapleBuildPipeline(config, context)
            paths = pipeline._base_stage_expected_paths("ttf")
            internal = [root / "internal" / path.name for path in paths]
            for path in internal:
                write_test_font(path)
            pipeline._cache_tracker.save_internal("ttf", internal)
            write_test_font(Path(context.output_ttf) / "old.ttf")
            write_test_font(Path(context.output_otf) / "old.otf")
            self.assertEqual(pipeline._prepare_execution_plan()[0], ())
            self.assertEqual(
                [p.read_bytes() for p in internal], [p.read_bytes() for p in paths]
            )
            pipeline.write_build_record()
            pipeline.archive_outputs()
            archives = list((Path(context.output_root) / "archive").glob("*.zip"))
            self.assertEqual(len(archives), 1)
            with ZipFile(archives[0]) as archive:
                self.assertEqual(
                    {name for name in archive.namelist() if name.endswith(".ttf")},
                    {path.name for path in paths},
                )

    def test_hinted_ttf_demand_matrix(self) -> None:
        font_config = make_font_config()
        font_config.nerd_font.enable = False
        font_config.cjk.entries = []

        cases = (
            ((["ttf"], True, "static", []), False),
            ((["ttf-autohint"], False, "static", []), True),
            ((["ttf-autohint"], True, "static", []), True),
            ((["otf"], True, "static", []), False),
            ((["woff2"], True, "static", []), False),
            ((["otf"], False, "static", [make_builtin_entry("cn")]), False),
            ((["otf"], True, "variable", [make_builtin_entry("cn")]), False),
            ((["otf"], True, "static", [make_builtin_entry("cn")]), True),
        )
        for (formats, hinted, cjk_format, entries), expected in cases:
            with self.subTest(
                formats=formats,
                hinted=hinted,
                cjk_format=cjk_format,
                cjk=bool(entries),
            ):
                font_config.behavior.formats = cast("list[BuildFormatId]", formats)
                font_config.feature.hinted = hinted
                font_config.behavior.cjk_output_format = cjk_format
                font_config.cjk.entries = entries
                self.assertEqual(font_config.needs_hinted_ttf(), expected)

        font_config.behavior.formats = ["otf"]
        font_config.feature.hinted = True
        font_config.behavior.cjk_output_format = "static"
        font_config.nerd_font.enable = True
        font_config.cjk.entries = [make_builtin_entry("cn")]
        self.assertTrue(font_config.needs_hinted_ttf())

        font_config.behavior.use_cjk_both = True
        self.assertTrue(font_config.needs_hinted_ttf())

    def test_cache_record_omits_cleaned_intermediate_ttf_stages(self) -> None:
        font_config = make_font_config()
        font_config.behavior.formats = ["otf"]
        font_config.feature.hinted = True
        font_config.nerd_font.enable = True
        pipeline = MapleBuildPipeline(
            font_config,
            make_runtime_context(Path("/tmp/maple-font-cache-stage-test")),
        )

        self.assertTrue(font_config.needs_hinted_ttf())
        self.assertNotIn("ttf", pipeline._requested_cache_stages())
        self.assertNotIn("ttf-autohint", pipeline._requested_cache_stages())

    def test_shared_inputs_track_designspace_mtime_but_not_runtime_controls(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source_dir = tmp_path / "source"
            source_dir.mkdir()
            designspace_text = (
                "<designspace format='5.0'><lib><dict>"
                "<key>GSDimensionPlugin.Dimensions</key><dict>"
                "<key>dimension-a</key><dict/></dict>"
                "</dict></lib></designspace>"
            )
            designspace = source_dir / "MapleMono.designspace"
            italic_designspace = source_dir / "MapleMono-Italic.designspace"
            designspace.write_text(designspace_text, encoding="utf-8")
            italic_designspace.write_text(designspace_text, encoding="utf-8")

            font_config = make_font_config()
            font_config.behavior.cache = True
            runtime_context = make_runtime_context(tmp_path)
            runtime_context.src_dir = str(source_dir)
            Path(runtime_context.output_root).mkdir(parents=True)
            pipeline = MapleBuildPipeline(font_config, runtime_context)
            pipeline.write_build_record()
            build_config = json.loads(
                (Path(runtime_context.output_root) / "build-config.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertNotIn("cache_identity", build_config)

            font_config.behavior.archive = not font_config.behavior.archive
            font_config.metrics.pool_size += 1
            unchanged = MapleBuildPipeline(font_config, runtime_context)
            self.assertTrue(unchanged._cache_matches_build())
            before = designspace.stat().st_mtime_ns

            designspace.write_text(
                designspace_text.replace("dimension-a", "dimension-b"),
                encoding="utf-8",
            )
            os.utime(designspace, ns=(before, before + 2_000_000_000))
            changed = MapleBuildPipeline(font_config, runtime_context)
            self.assertFalse(changed._cache_matches_build())

    def test_base_cache_identity_ignores_hinting_but_downstream_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime_context = make_runtime_context(Path(tmp))
            hinted = make_font_config()
            hinted.feature.hinted = True
            unhinted = make_font_config()
            unhinted.feature.hinted = False

            hinted_pipeline = MapleBuildPipeline(hinted, runtime_context)
            unhinted_pipeline = MapleBuildPipeline(unhinted, runtime_context)

            self.assertEqual(
                hinted_pipeline._stage_cache_identity("variable"),
                unhinted_pipeline._stage_cache_identity("variable"),
            )
            self.assertEqual(
                hinted_pipeline._stage_cache_identity("ttf"),
                unhinted_pipeline._stage_cache_identity("ttf"),
            )
            self.assertEqual(
                hinted_pipeline._stage_cache_identity("ttf-autohint"),
                unhinted_pipeline._stage_cache_identity("ttf-autohint"),
            )
            self.assertNotEqual(
                hinted_pipeline._stage_cache_identity("nf"),
                unhinted_pipeline._stage_cache_identity("nf"),
            )

            custom_param = make_font_config()
            custom_param.metrics.ttfautohint_param = {"Regular": "-f -W"}
            custom_pipeline = MapleBuildPipeline(custom_param, runtime_context)
            self.assertEqual(
                hinted_pipeline._stage_cache_identity("ttf"),
                custom_pipeline._stage_cache_identity("ttf"),
            )
            self.assertNotEqual(
                hinted_pipeline._stage_cache_identity("ttf-autohint"),
                custom_pipeline._stage_cache_identity("ttf-autohint"),
            )

    def test_cache_record_excludes_archive_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            font_config = make_font_config()
            font_config.behavior.formats = ["variable"]
            runtime_context = make_runtime_context(tmp_path)
            variable_dir = Path(runtime_context.output_variable)
            write_test_font(variable_dir / "MapleMono[wght].ttf")
            write_test_font(variable_dir / "MapleMono-Italic[wght].ttf")
            archive_dir = Path(runtime_context.output_root) / "archive"
            archive_dir.mkdir(parents=True)
            (archive_dir / "release.zip").write_bytes(b"archive")

            pipeline = MapleBuildPipeline(font_config, runtime_context)
            pipeline._mark_stage_rebuilt(
                "variable",
                pipeline._base_stage_expected_paths("variable"),
            )
            pipeline.write_build_record()

            record = json.loads(
                (Path(runtime_context.output_root) / "build-cache.json").read_text(
                    encoding="utf-8"
                )
            )
            recorded_paths = {
                path
                for stage in record["stages"].values()
                for path in stage["snapshot"]["files"]
            }
            self.assertFalse(
                any(path.startswith("archive/") for path in recorded_paths)
            )

    def test_cjk_base_cache_round_trip_and_invalidation(self) -> None:
        from dataclasses import replace
        from unittest.mock import patch

        from scripts.cjk.assets import static_base_dir
        from scripts.cjk.cache import variable_paths
        from scripts.cjk.resolver import CJKBaseResolver
        from scripts.pipeline.cjk.variable import ensure_cjk_variable_fonts

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = make_runtime_context(root)
            config = make_font_config()
            config.behavior.cache = True
            entry = make_custom_entry("JP")
            source = root / "source.ttf"
            source.write_bytes(b"source")
            build = replace(
                entry.build_config,
                source=replace(entry.build_config.source, path=source),
                output=CJKOutputConfig(dir=root / "assets"),
            )
            entry.build_config = build
            config.cjk.entries = [entry]
            static = (
                static_base_dir(build)
                / f"{build.naming.static_file_prefix}-Regular.ttf"
            )
            static.parent.mkdir(parents=True)
            variables = variable_paths(build)
            for path in variables:
                path.write_bytes(b"untracked")

            pipeline = MapleBuildPipeline(config, runtime)
            cache = pipeline._cache_tracker
            with patch("scripts.pipeline.cjk.variable.build_cjk_fonts") as generate:
                ensure_cjk_variable_fonts(entry, config, "", cache=cache)
                generate.assert_called_once()
            resolver = CJKBaseResolver(runtime, config, cache=cache)
            with patch.object(
                resolver,
                "_instantiate_static_from_variable",
                side_effect=lambda *_: static.write_bytes(b"static"),
            ):
                self.assertEqual(
                    resolver.resolve_static_base(entry, ["Regular"]).source_kind,
                    "local-variable",
                )
            pipeline.write_cache_record()
            record = json.loads(
                (Path(runtime.output_root) / "build-cache.json").read_text()
            )
            self.assertEqual(
                set(record["stages"]), {"jp-variable-base", "jp-static-base"}
            )

            cache = MapleBuildPipeline(config, runtime)._cache_tracker
            self.assertTrue(cache.cjk_base(entry))
            self.assertEqual(
                CJKBaseResolver(runtime, config, cache=cache)
                .resolve_static_base(entry, ["Regular"])
                .source_kind,
                "local-static",
            )
            os.utime(static, (1000000000, 1000000000))
            self.assertFalse(cache.cjk_base(entry, ["Regular"]))
            self.assertTrue(cache.cjk_base(entry))
            os.utime(source, (1000000000, 1000000000))
            self.assertFalse(cache.cjk_base(entry))

    def test_final_stage_snapshot_excludes_source_cjk_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            runtime_context = make_runtime_context(tmp_path)
            font_config = make_font_config()
            font_config.nerd_font.enable = False
            font_config.behavior.cache = True
            entry = make_custom_entry("JP")
            source_cache_dir = tmp_path / "source" / "cjk" / "jp"
            entry.build_config = CJKBuildConfig(
                source=entry.build_config.source,
                output=CJKOutputConfig(dir=source_cache_dir),
            )
            font_config.cjk.entries = [entry]

            source_marker = source_cache_dir / "MapleMono-JP-VF.ttf"
            source_marker.parent.mkdir(parents=True)
            source_marker.write_bytes(b"source-cache")
            font_config.behavior.debug = True
            pipeline = MapleBuildPipeline(font_config, runtime_context)
            for final_output in pipeline._cjk_stage_expected_paths("JP"):
                write_test_font(final_output)
            pipeline._mark_stage_rebuilt(
                "jp-static",
                pipeline._cjk_stage_expected_paths("JP"),
            )
            pipeline.write_build_record()

            record = json.loads(
                (Path(runtime_context.output_root) / "build-cache.json").read_text(
                    encoding="utf-8"
                )
            )
            recorded_paths = {
                path
                for stage in record["stages"].values()
                for path in stage["snapshot"]["files"]
            }
            self.assertEqual(
                recorded_paths,
                {
                    "JP/MapleMono-JP-Regular.ttf",
                    "JP/MapleMono-JP-Italic.ttf",
                },
            )
            self.assertTrue(source_marker.is_file())

    def test_partial_cache_preserves_untouched_stages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            runtime_context = make_runtime_context(tmp_path)

            var_config = make_font_config()
            var_config.nerd_font.enable = False
            var_config.behavior.cache = True
            var_config.behavior.debug = True
            var_config.behavior.formats = ["variable"]
            var_pipeline = MapleBuildPipeline(var_config, runtime_context)
            for path in var_pipeline._base_stage_expected_paths("variable"):
                write_test_font(path)
            var_pipeline._mark_stage_rebuilt(
                "variable",
                var_pipeline._base_stage_expected_paths("variable"),
            )
            var_pipeline.write_build_record()

            ttf_config = make_font_config()
            ttf_config.nerd_font.enable = False
            ttf_config.behavior.cache = True
            ttf_config.behavior.debug = True
            ttf_config.behavior.formats = ["ttf"]
            ttf_pipeline = MapleBuildPipeline(ttf_config, runtime_context)
            ttf_pipeline._cache_matches_build()
            for path in ttf_pipeline._base_stage_expected_paths("ttf"):
                write_test_font(path)
            ttf_pipeline._mark_stage_rebuilt(
                "ttf",
                ttf_pipeline._base_stage_expected_paths("ttf"),
            )
            ttf_pipeline.write_build_record()

            both_config = make_font_config()
            both_config.nerd_font.enable = False
            both_config.behavior.cache = True
            both_config.behavior.debug = True
            both_config.behavior.formats = ["variable", "ttf"]
            both_pipeline = MapleBuildPipeline(both_config, runtime_context)
            self.assertEqual(both_pipeline._prepare_execution_plan()[0], ())
            data = json.loads(
                (Path(runtime_context.output_root) / "build-cache.json").read_text()
            )
            self.assertEqual(data["base"]["config"]["width"], both_config.width)
            self.assertNotIn("feature_freeze", json.dumps(data["stages"]))
            both_config.feature.width = "slim"
            changed = MapleBuildPipeline(both_config, runtime_context)
            changed.write_build_config()
            self.assertFalse(changed._cache_matches_build())

    def test_internal_woff2_cache_hit_skips_unexposed_ttf_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            runtime_context = make_runtime_context(tmp_path)

            font_config = make_font_config()
            font_config.nerd_font.enable = False
            font_config.behavior.cache = True
            font_config.behavior.formats = ["woff2"]
            first_pipeline = MapleBuildPipeline(font_config, runtime_context)
            for path in first_pipeline._base_stage_expected_paths("woff2"):
                write_test_font(path)
            first_pipeline._mark_stage_rebuilt(
                "woff2",
                first_pipeline._base_stage_expected_paths("woff2"),
            )
            first_pipeline.write_build_record()

            second_pipeline = MapleBuildPipeline(font_config, runtime_context)
            base_formats, build_autohint, _ctx, reused = (
                second_pipeline._prepare_execution_plan()
            )
            self.assertEqual(base_formats, ())
            self.assertFalse(build_autohint)
            self.assertTrue(reused["woff2"])

    def test_unexposed_ttf_stages_into_temp_internal_dir_on_miss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            runtime_context = make_runtime_context(tmp_path)

            font_config = make_font_config()
            font_config.nerd_font.enable = False
            font_config.behavior.cache = True
            font_config.behavior.formats = ["woff2"]
            pipeline = MapleBuildPipeline(font_config, runtime_context)
            base_formats, build_autohint, stage_ctx, reused = (
                pipeline._prepare_execution_plan()
            )
            self.assertEqual(base_formats, ("ttf",))
            self.assertFalse(build_autohint)
            self.assertFalse(reused["woff2"])
            self.assertEqual(
                Path(stage_ctx.output_ttf),
                Path(runtime_context.output_dir) / "temp" / "internal" / "TTF",
            )


if __name__ == "__main__":
    unittest.main()
