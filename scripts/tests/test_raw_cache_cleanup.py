from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.config.base import ResolvedConfig
from scripts.pipeline.cache.identity import compilation_identity
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.tests.pipeline_fixtures import make_runtime_context, write_test_font


def _make_config(*, debug: bool = False, cleanup: bool = False) -> ResolvedConfig:
    config = ResolvedConfig()
    config.behavior.formats = ["variable", "ttf"]
    config.behavior.debug = debug
    config.behavior.least_styles = not debug
    config.behavior.cleanup = cleanup
    config.nerd_font.enable = False
    config.identity.family_name = "Maple Mono Debug" if debug else "Maple Mono"
    config.identity.family_name_compact = "MapleMonoDebug" if debug else "MapleMono"
    config.identity.version_tag = "v7.9"
    config.identity.version = "7.9"
    config.identity.font_version = "7.900"
    config.identity.version_str = "Version 7.900"
    return config


class RawCacheAndCleanupTest(unittest.TestCase):
    def test_compiler_cache_reuses_only_complete_matching_sets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = _make_config()
            context = make_runtime_context(root)
            cache = MapleBuildPipeline(config, context).cache
            outputs = {
                "ttf": [root / "ttf" / "Regular.ttf"],
                "variable": [root / "variable" / "regular.ttf"],
            }
            for fmt, paths in outputs.items():
                paths[0].parent.mkdir()
                paths[0].write_text(fmt)
            cache.save_compilation(outputs)
            stamp = outputs["ttf"][0].stat().st_mtime_ns
            self.assertFalse(cache.restore_compilation({"ttf": outputs["ttf"]}))
            for paths in outputs.values():
                paths[0].unlink()
            self.assertTrue(cache.restore_compilation(outputs))
            self.assertEqual(outputs["ttf"][0].stat().st_mtime_ns, stamp)
            self.assertEqual(outputs["variable"][0].read_text(), "variable")

            # Neither an incomplete producer nor an interrupted copy can
            # overwrite the prior complete generation.
            outputs["variable"][0].unlink()
            with self.assertRaises(FileNotFoundError):
                cache.save_compilation(outputs)
            self.assertTrue(cache.restore_compilation(outputs))
            outputs["ttf"][0].write_text("replacement")
            with (
                patch("shutil.copy2", side_effect=OSError("copy failed")),
                self.assertRaises(OSError),
            ):
                cache.save_compilation(outputs)
            self.assertTrue(cache.restore_compilation(outputs))
            self.assertEqual(outputs["ttf"][0].read_text(), "ttf")

            # Check the entire set before making even the first output visible.
            cache_dir = Path(context.output_root) / ".cache" / "gftools"
            cached = next(cache_dir.glob("*/variable/regular.ttf"))
            cached.write_text("broken")
            outputs["ttf"][0].write_text("leave this alone")
            self.assertFalse(cache.restore_compilation(outputs))
            self.assertEqual(outputs["ttf"][0].read_text(), "leave this alone")

    def test_configuration_switches_restore_the_previous_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context = make_runtime_context(root)
            config = _make_config()
            outputs = {"variable": [root / "regular.ttf", root / "italic.ttf"]}
            for setting in ("enable", "ignore"):
                config.feature_freeze["cv01"] = setting
                tracker = MapleBuildPipeline(config, context).cache
                self.assertFalse(tracker.restore_compilation(outputs))
                for path in outputs["variable"]:
                    path.write_text(setting)
                tracker.save_compilation(outputs)
            config.feature_freeze["cv01"] = "enable"
            self.assertTrue(
                MapleBuildPipeline(config, context).cache.restore_compilation(outputs)
            )
            self.assertEqual(
                [p.read_text() for p in outputs["variable"]], ["enable", "enable"]
            )

    def test_base_compilation_ignores_maple_postprocessing_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pipeline = MapleBuildPipeline(
                _make_config(), make_runtime_context(Path(tmp))
            )
            base = pipeline.cache.current_build_identity()
            raw = compilation_identity(base)
            updated = {
                **base,
                "version_str": "changed",
                "config": {**base["config"], "codepoint_alias": {"A": "B"}},
            }
            self.assertEqual(raw, compilation_identity(updated))
            renamed = {
                **base,
                "config": {**base["config"], "family_name": "Custom Family"},
            }
            self.assertNotEqual(raw, compilation_identity(renamed))

    def test_derived_only_builds_restore_after_config_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context = make_runtime_context(root)
            config = _make_config()
            config.behavior.formats = ["woff2"]
            for width in ("default", "slim"):
                config.feature.width = width
                pipeline = MapleBuildPipeline(config, context)
                execution = pipeline.session.schedule()
                self.assertEqual(execution.base_formats, ("ttf",))
                for stage in ("ttf", "woff2"):
                    paths = pipeline.session.base_paths(stage, execution.context)
                    for path in paths:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(width)
                    pipeline.cache.mark_stage_rebuilt(stage, paths)
                pipeline.session.finish_stages(execution)
                pipeline.write_build_record()
            config.feature.width = "default"
            third = MapleBuildPipeline(config, context)
            self.assertEqual(third.session.schedule().reused, frozenset({"woff2"}))
            self.assertFalse(Path(context.output_ttf).exists())
            self.assertEqual(
                [p.read_text() for p in third.session.base_paths("woff2")],
                ["default"] * 4,
            )

    def test_derived_identity_uses_actual_public_upstream_stamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            context = make_runtime_context(Path(tmp))
            config = _make_config()
            config.behavior.formats = ["ttf", "woff2"]
            first = MapleBuildPipeline(config, context)
            for stage in ("ttf", "woff2"):
                paths = first.session.base_paths(stage)
                for path in paths:
                    write_test_font(path)
                first.cache.mark_stage_rebuilt(stage, paths)
            first.write_build_record()
            config.behavior.formats = ["woff2"]
            self.assertIn(
                "woff2", MapleBuildPipeline(config, context).session.schedule().reused
            )
            path = first.session.base_paths("ttf")[0]
            stamp = path.stat().st_mtime_ns
            os.utime(path, ns=(stamp, stamp + 1_000_000_000))
            self.assertNotIn(
                "woff2", MapleBuildPipeline(config, context).session.schedule().reused
            )

    def test_mixed_cache_prunes_requested_ttf_after_otf_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = _make_config()
            config.behavior.formats = ["ttf"]
            config.behavior.least_styles = False
            config.metrics.pool_size = 1
            ctx = make_runtime_context(root)
            warm = MapleBuildPipeline(config, ctx)
            original = warm.session.base_paths("ttf")
            for path in original:
                write_test_font(path)
            warm.cache.mark_stage_rebuilt("ttf", original)
            warm.write_build_record()
            self.assertEqual(len(original), 16)

            config.behavior.formats = ["ttf", "otf"]
            config.behavior.least_styles = True
            counts: list[int] = []

            def prepare(_session, execution, _executor, temp_path):
                self.assertEqual(execution.base_formats, ("otf",))
                self.assertIn("ttf", execution.reused)
                counts.append(len(list(Path(ctx.output_ttf).glob("*.ttf"))))
                raw = temp_path / "otf"
                raw.mkdir(parents=True)
                for path in MapleBuildPipeline(config, ctx).session.base_paths("otf"):
                    (raw / path.name).touch()
                return {
                    "otf": [
                        raw / p.name
                        for p in MapleBuildPipeline(config, ctx).session.base_paths(
                            "otf"
                        )
                    ]
                }

            def postprocess(job):
                output = Path(job.output_dir) / Path(job.input_path).name
                write_test_font(output)
                return output

            with (
                patch(
                    "scripts.pipeline.stages.base._compile_or_restore",
                    side_effect=RuntimeError("OTF failed"),
                ),
                self.assertRaisesRegex(RuntimeError, "OTF failed"),
            ):
                MapleBuildPipeline(config, ctx).build()
            self.assertEqual(set(Path(ctx.output_ttf).glob("*.ttf")), set(original))

            with (
                patch(
                    "scripts.pipeline.stages.base._compile_or_restore",
                    side_effect=prepare,
                ),
                patch(
                    "scripts.pipeline.stages.base.postprocess_static_font_job",
                    side_effect=postprocess,
                ),
            ):
                warm_subset = MapleBuildPipeline(config, ctx)
                warm_subset.build()
            self.assertEqual(counts, [16])
            self.assertEqual(len(warm_subset.session.base_paths("otf")), 4)
            for stage, directory in (("ttf", ctx.output_ttf), ("otf", ctx.output_otf)):
                self.assertEqual(
                    set(Path(directory).iterdir()),
                    set(warm_subset.session.base_paths(stage)),
                )

    def test_cleanup_flag_removes_intermediate_cache_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = _make_config(debug=False, cleanup=True)
            ctx = make_runtime_context(root)
            cache_dir = Path(ctx.output_root) / ".cache"
            (cache_dir / "gftools").mkdir(parents=True, exist_ok=True)
            (cache_dir / "gftools" / "dummy.ttf").write_bytes(b"x")

            with (
                patch("scripts.pipeline.orchestrator.build_base_stage"),
                patch("scripts.pipeline.orchestrator.build_derived_stage"),
                patch("scripts.pipeline.orchestrator.build_cjk_stage"),
                patch(
                    "scripts.pipeline.orchestrator.MapleBuildPipeline.write_build_record"
                ),
            ):
                MapleBuildPipeline(cfg, ctx).build()

            self.assertFalse(cache_dir.exists())


if __name__ == "__main__":
    unittest.main()
