from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.config.base import ResolvedConfig
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.tests.pipeline_fixtures import make_runtime_context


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
                for style in ("regular", "italic"):
                    (fm_ctx.raw_variable_dir / f"{style}.ttf").write_bytes(b"raw-vf")
                for style in ("Regular", "Bold", "Italic", "BoldItalic"):
                    (fm_ctx.raw_ttf_dir / f"MapleMono-{style}.ttf").write_bytes(
                        b"raw-ttf"
                    )
                return "gftools-raw-recipe"

            def fake_var(cfg, ctx, _fm_ctx, _exec):
                out_dir = Path(ctx.output_variable)
                out_dir.mkdir(parents=True, exist_ok=True)
                paths = [
                    out_dir / f"{cfg.family_name_compact}[wght].ttf",
                    out_dir / f"{cfg.family_name_compact}-Italic[wght].ttf",
                ]
                for p in paths:
                    p.write_bytes(b"var")
                return paths

            def fake_static(cfg, ctx, fm_ctx, fmt, target_styles, _exec):
                out_dir = Path(ctx.output_ttf)
                out_dir.mkdir(parents=True, exist_ok=True)
                restored = sorted(fm_ctx.raw_ttf_dir.glob(f"*.{fmt}"))
                styles = target_styles or ["Regular", "Bold", "Italic", "BoldItalic"]
                self.assertEqual(len(restored), len(styles))
                paths = [
                    out_dir / f"{cfg.family_name_compact}-{s}.{fmt}" for s in styles
                ]
                for p in paths:
                    p.write_bytes(b"ttf")
                return paths

            with (
                patch(
                    "scripts.pipeline.stage_runners.prepare_fontmake_sources",
                    side_effect=fake_prepare,
                ) as prepare_mock,
                patch(
                    "scripts.pipeline.stage_runners.compile_fontmake_formats",
                    side_effect=fake_compile,
                ) as compile_mock,
                patch(
                    "scripts.pipeline.stage_runners.build_variable_fonts",
                    side_effect=fake_var,
                ),
                patch(
                    "scripts.pipeline.stage_runners.build_static_fonts",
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

    def test_cleanup_flag_removes_intermediate_cache_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = _make_config(debug=False, cleanup=True)
            ctx = make_runtime_context(root)
            cache_dir = Path(ctx.output_root) / ".cache"
            (cache_dir / "raw-variable").mkdir(parents=True, exist_ok=True)
            (cache_dir / "raw-variable" / "dummy.ttf").write_bytes(b"x")

            with (
                patch(
                    "scripts.pipeline.orchestrator.MapleBuildPipeline._build_base_outputs"
                ),
                patch(
                    "scripts.pipeline.orchestrator.MapleBuildPipeline._build_derived_outputs"
                ),
                patch(
                    "scripts.pipeline.orchestrator.MapleBuildPipeline._build_cjk_outputs"
                ),
                patch(
                    "scripts.pipeline.orchestrator.MapleBuildPipeline.write_build_record"
                ),
            ):
                MapleBuildPipeline(cfg, ctx).build()

            self.assertFalse(cache_dir.exists())


if __name__ == "__main__":
    unittest.main()
