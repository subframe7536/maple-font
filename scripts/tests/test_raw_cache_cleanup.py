from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.config.base import ResolvedConfig
from scripts.pipeline.cache.identity import compilation_identity
from scripts.pipeline.cache.instances import InstanceCache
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
    def test_instance_cache_retains_subsets_and_rejects_stale_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = InstanceCache(root / "instances", {"source": 1})
            paths = [root / f"instance{i}.ufo.json" for i in range(2)]
            for path in paths:
                path.write_bytes(b"test")
                cache.open("regular", "args").save([path])
                path.unlink()
            store = cache.open("regular", "args")
            for path in paths:
                self.assertTrue(store.restore(path))
                self.assertEqual(path.read_bytes(), b"test")
            self.assertFalse(cache.open("italic", "args").restore(paths[0]))
            self.assertFalse(cache.open("regular", "new").restore(paths[0]))
            changed = InstanceCache(cache.root, {"source": 2})
            self.assertFalse(changed.open("regular", "args").restore(paths[0]))
            (store.root / paths[0].name).write_bytes(b"")
            self.assertFalse(store.restore(paths[0]))
            self.assertTrue(store.restore(paths[1]))

    def test_cache_keys_separate_interpolation_compilation_and_postprocessing(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pipeline = MapleBuildPipeline(
                _make_config(), make_runtime_context(Path(tmp))
            )
            base = pipeline.cache.current_build_identity()
            raw = compilation_identity(base)
            instances = compilation_identity(base, instances=True)
            updated = {
                **base,
                "version_str": "changed",
                "config": {**raw["config"], "codepoint_alias": {"A": "B"}},
            }
            self.assertEqual(raw, compilation_identity(updated))
            self.assertNotIn("production_names", base)
            self.assertEqual(instances, compilation_identity(updated, instances=True))
            updated["sources"] = {"changed": True}
            self.assertNotEqual(
                instances, compilation_identity(updated, instances=True)
            )

    def test_debug_build_reuses_raw_gftools_cache_without_recompiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            normal_cfg = _make_config(debug=False)
            debug_cfg = _make_config(debug=True)
            normal_ctx = make_runtime_context(root)
            debug_ctx = make_runtime_context(root)

            def fake_prepare(_cfg, ctx, _exec):
                temp_path = Path(ctx.output_dir) / "temp" / "fontmake"
                raw_var = temp_path / "raw" / "variable"
                raw_ttf = temp_path / "raw" / "ttf"
                raw_otf = temp_path / "raw" / "otf"
                raw_var.mkdir(parents=True, exist_ok=True)
                raw_ttf.mkdir(parents=True, exist_ok=True)
                raw_otf.mkdir(parents=True, exist_ok=True)
                return SimpleNamespace(
                    temp_path=temp_path,
                    raw_variable_dir=raw_var,
                    raw_ttf_dir=raw_ttf,
                    raw_otf_dir=raw_otf,
                    sources=[
                        SimpleNamespace(style="regular"),
                        SimpleNamespace(style="italic"),
                    ],
                )

            def fake_compile(fm_ctx, _formats, *_args, **_kwargs):
                if "variable" in _formats:
                    for style in ("regular", "italic"):
                        (fm_ctx.raw_variable_dir / f"{style}.ttf").write_bytes(
                            b"raw-vf"
                        )
                if "ttf" in _formats:
                    for style in ("Regular", "Bold", "Italic", "BoldItalic"):
                        (fm_ctx.raw_ttf_dir / f"MapleMono-{style}.ttf").write_bytes(
                            b"raw-ttf"
                        )
                return "gftools-raw-recipe"

            normal_cfg.metrics.pool_size = debug_cfg.metrics.pool_size = 1

            def fake_var(job):
                self.assertEqual(Path(job.raw_path).read_bytes(), b"raw-vf")
                suffix = "-Italic" if job.style == "italic" else ""
                out = (
                    Path(job.runtime_context.output_variable)
                    / f"{job.font_config.family_name_compact}{suffix}[wght].ttf"
                )
                out.write_bytes(b"var")
                return out

            def fake_static(job):
                source = Path(job.input_path)
                self.assertEqual(source.read_bytes(), b"raw-ttf")
                if job.font_config.debug:
                    self.assertEqual(
                        {p.name for p in source.parent.glob("*.ttf")},
                        {"MapleMono-Regular.ttf", "MapleMono-Italic.ttf"},
                    )
                style = source.stem.rsplit("-", 1)[1]
                out = (
                    Path(job.output_dir)
                    / f"{job.font_config.family_name_compact}-{style}.ttf"
                )
                out.write_bytes(b"ttf")
                return out

            with (
                patch(
                    "scripts.pipeline.stages.base.prepare_fontmake_sources",
                    side_effect=fake_prepare,
                ) as prepare_mock,
                patch(
                    "scripts.pipeline.stages.base.compile_fontmake_formats",
                    side_effect=fake_compile,
                ) as compile_mock,
                patch(
                    "scripts.pipeline.stages.base.postprocess_variable_font_job",
                    side_effect=fake_var,
                ),
                patch(
                    "scripts.pipeline.stages.base.postprocess_static_font_job",
                    side_effect=fake_static,
                ),
            ):
                MapleBuildPipeline(normal_cfg, normal_ctx).build()
                self.assertEqual(prepare_mock.call_count, 1)
                self.assertEqual(compile_mock.call_count, 1)
                cache_dir = Path(normal_ctx.output_root) / ".cache"
                self.assertTrue((cache_dir / "raw-variable").is_dir())
                self.assertTrue((cache_dir / "raw-ttf").is_dir())

                prepare_mock.reset_mock()
                compile_mock.reset_mock()
                MapleBuildPipeline(debug_cfg, debug_ctx).build()
                prepare_mock.assert_not_called()
                compile_mock.assert_not_called()
                self.assertEqual(
                    sorted(p.name for p in Path(debug_ctx.output_variable).iterdir()),
                    ["MapleMonoDebug-Italic[wght].ttf", "MapleMonoDebug[wght].ttf"],
                )
                self.assertEqual(
                    sorted(p.name for p in Path(debug_ctx.output_ttf).iterdir()),
                    ["MapleMonoDebug-Italic.ttf", "MapleMonoDebug-Regular.ttf"],
                )

                # A mixed hit must restore each cached TTF once, after preparation.
                (cache_dir / "raw-variable" / "regular.ttf").unlink()
                with patch("shutil.copyfile", wraps=shutil.copyfile) as copy:
                    MapleBuildPipeline(normal_cfg, normal_ctx).build()
                self.assertEqual(compile_mock.call_args.args[1], ("variable",))
                restored = [
                    call
                    for call in copy.call_args_list
                    if Path(call.args[0]).parent == cache_dir / "raw-ttf"
                ]
                self.assertEqual(len(restored), 4)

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
                return SimpleNamespace(raw_otf_dir=raw)

            def postprocess(job):
                output = Path(job.output_dir) / Path(job.input_path).name
                write_test_font(output)
                return output

            with (
                patch(
                    "scripts.pipeline.stages.base._prepare_raw_fonts",
                    side_effect=RuntimeError("OTF failed"),
                ),
                self.assertRaisesRegex(RuntimeError, "OTF failed"),
            ):
                MapleBuildPipeline(config, ctx).build()
            self.assertEqual(set(Path(ctx.output_ttf).glob("*.ttf")), set(original))

            with (
                patch(
                    "scripts.pipeline.stages.base._prepare_raw_fonts",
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
            (cache_dir / "raw-variable").mkdir(parents=True, exist_ok=True)
            (cache_dir / "raw-variable" / "dummy.ttf").write_bytes(b"x")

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
