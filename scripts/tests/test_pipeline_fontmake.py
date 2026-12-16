from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

from scripts.font_ops.fonttools import load_font
from scripts.font_ops.glyphs import (
    FontmakeBranchJob,
    _compile_fontmake_branch,
    _use_windows_module_launcher,
)
from scripts.pipeline.fontmake import (
    PreparedFontmakeSource,
    postprocess_static_font,
    prepare_fontmake_sources,
)
from scripts.tests.pipeline_fixtures import (
    make_font_config,
    make_runtime_context,
)
from scripts.tests.test_font_ops_metadata import _build_ribbi_test_font

if TYPE_CHECKING:
    from concurrent.futures import Executor


class PipelineFontmakeTest(unittest.TestCase):
    def test_windows_gftools_rules_skip_console_launchers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "  command = python -m gftools.builder.jobrunner cmd /c fontmake -i $name\n"
                "  command = python -m gftools.builder.jobrunner cmd $\n    /c fontmake -o ttf $in\n"
                "  command = python -m gftools.builder.jobrunner cmd /c $\n    fontmake -o variable $in\n"
                "  command = cmd /c copy $in $out\n",
                encoding="utf-8",
            )
            _use_windows_module_launcher(
                graph, r"E:\Maple Mono\.venv\Scripts\python.exe"
            )
            text = graph.read_text(encoding="utf-8")
            self.assertEqual(
                text.count(
                    r'jobrunner "E:\Maple Mono\.venv\Scripts\python.exe" -m fontmake'
                ),
                3,
            )
            self.assertIn("cmd /c copy $in $out", text)
            self.assertIn("-o variable $in", text)

    def test_gftools_uses_project_workspace_instead_of_system_temp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp).resolve() / "project"
            project.mkdir()
            source = project / "source.designspace"
            source.write_text(
                '<designspace format="5.0"><sources><source filename="Regular.ufo"/></sources></designspace>',
                encoding="utf-8",
            )
            output = project / "build" / "variable.ttf"
            with (
                patch("scripts.font_ops.glyphs.subprocess.run") as run,
                patch("scripts.font_ops.glyphs._use_windows_module_launcher"),
            ):
                run.return_value.returncode = 0
                with patch("scripts.font_ops.glyphs.shutil.copyfile"):
                    _compile_fontmake_branch(
                        FontmakeBranchJob(source, "variable", output)
                    )
            self.assertEqual(run.call_count, 2)
            self.assertEqual(
                run.call_args_list[1].args[0], [sys.executable, "-m", "ninja", "-j1"]
            )
            for call in run.call_args_list:
                root = call.kwargs["cwd"]
                self.assertEqual(root.parent, output.parent)
                for key in ("TMPDIR", "TEMP", "TMP"):
                    self.assertEqual(call.kwargs["env"][key], str(root))
                self.assertFalse(root.exists())

    def test_prepare_sources_resolves_regular_vertical_metric(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            font_config = make_font_config()
            font_config.feature.line_height = 1.2
            runtime_context = make_runtime_context(tmp_path)
            executor_mock = MagicMock()
            executor_mock.map.return_value = (
                PreparedFontmakeSource(
                    "regular",
                    "regular.designspace",
                    (1100, -300),
                ),
                PreparedFontmakeSource(
                    "italic",
                    "italic.designspace",
                    (1080, -320),
                ),
            )

            context = prepare_fontmake_sources(
                font_config,
                runtime_context,
                cast("Executor", executor_mock),
            )

            self.assertEqual(runtime_context.resolved_vertical_metric, (1100, -300))
            self.assertEqual(len(context.sources), 2)
            jobs = executor_mock.map.call_args.args[1]
            self.assertEqual(
                {job.feature_file_path for job in jobs},
                {
                    runtime_context.feature_file_path(False),
                    runtime_context.feature_file_path(True),
                },
            )
            self.assertTrue(all(job.font_config is font_config for job in jobs))

    def test_postprocess_static_font_sets_ribbi_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            runtime_context = make_runtime_context(root)
            for style, is_italic, weight, exp_fs, exp_mac in (
                ("Regular", False, 400, 0xC0, 0x00),
                ("Bold", False, 700, 0xA0, 0x01),
                ("Italic", True, 400, 0x81, 0x02),
                ("BoldItalic", True, 700, 0xA1, 0x03),
                ("SemiBold", False, 600, 0xC0, 0x00),
                ("SemiBoldItalic", True, 600, 0x81, 0x02),
            ):
                with self.subTest(style=style):
                    src = root / "raw" / f"MapleMono-{style}.ttf"
                    font = _build_ribbi_test_font(
                        src,
                        italic_angle_deg=10.0 if is_italic else 0.0,
                        fs_selection=0xC0,
                        mac_style=0x00,
                        weight_class=weight,
                    )
                    font.close()
                    out_path = postprocess_static_font(
                        src,
                        root / "out",
                        font_config,
                        runtime_context,
                    )
                    saved = load_font(out_path)
                    try:
                        self.assertEqual(saved.table("OS/2").fsSelection, exp_fs)
                        self.assertEqual(saved.table("head").macStyle, exp_mac)
                    finally:
                        saved.close()

    def test_canonical_source_fast_path_reuses_committed_designspace_and_preserves_internal_temp(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            runtime_context = make_runtime_context(root)
            runtime_context.src_dir = str(
                Path(__file__).resolve().parents[2] / "sources"
            )

            internal_dir = (
                Path(runtime_context.output_dir) / "temp" / "internal" / "TTF"
            )
            internal_dir.mkdir(parents=True)
            marker = internal_dir / "keep.ttf"
            marker.write_bytes(b"internal")

            context = prepare_fontmake_sources(font_config, runtime_context)
            self.assertTrue(marker.is_file())
            self.assertEqual(
                {Path(source.designspace_path).parent for source in context.sources},
                {Path(runtime_context.src_dir).resolve()},
            )
            self.assertEqual(
                {source.vertical_metric for source in context.sources},
                {(1020, -300)},
            )
            self.assertFalse((context.temp_path / "prepared").exists())

    def test_canonical_source_falls_back_when_feature_overrides_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            font_config.feature.normal = True
            runtime_context = make_runtime_context(root)
            runtime_context.src_dir = str(
                Path(__file__).resolve().parents[2] / "sources"
            )

            context = prepare_fontmake_sources(font_config, runtime_context)
            self.assertTrue((context.temp_path / "prepared").is_dir())
            self.assertTrue(
                all(
                    Path(source.designspace_path).is_relative_to(context.temp_path)
                    for source in context.sources
                )
            )


if __name__ == "__main__":
    unittest.main()
