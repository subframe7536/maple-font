from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, patch

from scripts.font_ops.fonttools import load_font
from scripts.pipeline.base import postprocess_static_font
from scripts.pipeline.compile import compile_fontmake_formats
from scripts.pipeline.compiler import FontmakeBranchJob
from scripts.pipeline.compiler.branches import _compile_fontmake_branch
from scripts.pipeline.compiler.googlefonts import (
    _build_fvar_instances_from_designspaces,
    _build_stat_config_from_designspaces,
    _stream_command,
)
from scripts.pipeline.compiler.ninja import (
    _annotate_ninja_descriptions,
    _order_fvar_after_stat_stamps,
    _rewrite_stat_postprocess_rules,
    _select_ninja_targets,
    _strip_implicit_ufo_filter_arg,
    _strip_implicit_ufo_filters_from_graph,
    _use_windows_module_launcher,
)
from scripts.pipeline.sources import (
    FontmakeBuildContext,
    PreparedFontmakeSource,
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
    def test_static_formats_share_one_interpolation_per_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctx = FontmakeBuildContext(
                root,
                root / "variable",
                root / "ttf",
                root / "otf",
                (
                    PreparedFontmakeSource(
                        "regular", "sources/MapleMono.designspace", (0, 0)
                    ),
                    PreparedFontmakeSource(
                        "italic", "sources/MapleMono-Italic.designspace", (0, 0)
                    ),
                ),
            )
            with patch("scripts.pipeline.compile.compile_fontmake_branches") as raw:
                compile_fontmake_formats(
                    ctx,
                    ("variable", "otf", "ttf"),
                    worker_budget=7,
                    target_styles=["Regular", "Italic"],
                )
            self.assertEqual(raw.call_count, 2)
            var_jobs = raw.call_args_list[0].args[0]
            static_jobs = raw.call_args_list[1].args[0]
            self.assertEqual([j.label for j in var_jobs], ["variable", "variable"])
            self.assertEqual([j.ninja_workers for j in var_jobs], [1, 1])
            self.assertEqual([j.label for j in static_jobs], ["ttf+otf", "ttf+otf"])
            self.assertEqual([j.ninja_workers for j in static_jobs], [4, 3])
            self.assertEqual(static_jobs[0].otf_target, ctx.raw_otf_dir)
            self.assertEqual(static_jobs[0].target, ctx.raw_ttf_dir)
            with patch("scripts.pipeline.compile.compile_fontmake_branches") as raw:
                compile_fontmake_formats(ctx, ("otf",), worker_budget=1)
            self.assertEqual([j.label for j in raw.call_args.args[0]], ["otf", "otf"])
            self.assertEqual([j.ninja_workers for j in raw.call_args.args[0]], [1, 1])
            with patch("scripts.pipeline.compile.compile_fontmake_branches") as raw:
                compile_fontmake_formats(ctx, ("ttf",), worker_budget=5)
            self.assertEqual([j.ninja_workers for j in raw.call_args.args[0]], [3, 2])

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
                patch("scripts.pipeline.compiler.branches.subprocess.run") as run,
                patch(
                    "scripts.pipeline.compiler.branches._use_windows_module_launcher"
                ),
            ):
                run.return_value.returncode = 0
                with patch("scripts.pipeline.compiler.branches.shutil.copyfile"):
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

    def test_rewrite_stat_postprocess_rules_quotes_spaces_cross_platform(self) -> None:
        sample = (
            "rule buildSTAT-postprocess\n"
            "  command = cmd /c gftools-gen-stat --inplace $args -- $in $stamp\n"
            "build /tmp/my$ dir/tmp1.buildStatstamp: buildSTAT-postprocess $\n"
            "    out/variable/MapleMono[wght].ttf out/variable/MapleMono-Italic[wght].ttf\n"
            "  stamp =  && touch /tmp/my dir/tmp1.buildStatstamp\n"
            "  postprocess = buildStat\n"
            "  args = --src /tmp/my dir/tmpsrc$\n"
            "    _file\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            graph_posix = Path(tmp) / "posix.ninja"
            graph_posix.write_text(sample, encoding="utf-8")
            _rewrite_stat_postprocess_rules(
                graph_posix, "/opt/my python/bin/python", is_windows=False
            )
            posix_out = graph_posix.read_text(encoding="utf-8")
            self.assertIn(
                "'/opt/my python/bin/python' -m scripts.pipeline.compiler.stat_stamp "
                "--gen-stat-stamp $out -- --inplace $maple_stat_args -- $in",
                posix_out,
            )
            self.assertIn(
                "maple_stat_args = --src '/tmp/my dir/tmpsrc_file'", posix_out
            )
            self.assertNotIn("&& touch", posix_out)

            graph_win = Path(tmp) / "win.ninja"
            graph_win.write_text(
                sample.replace("/tmp/my dir/", "D:\\my dir\\"), encoding="utf-8"
            )
            _rewrite_stat_postprocess_rules(
                graph_win, r"C:\Program Files\Python\python.exe", is_windows=True
            )
            win_out = graph_win.read_text(encoding="utf-8")
            self.assertIn(
                r'"C:\Program Files\Python\python.exe" -m scripts.pipeline.compiler.stat_stamp '
                "--gen-stat-stamp $out -- --inplace $maple_stat_args -- $in",
                win_out,
            )
            self.assertIn(r'maple_stat_args = --src "D:\my dir\tmpsrc_file"', win_out)
            self.assertNotIn("&& touch", win_out)

    def test_windows_launcher_rewrites_gftools_and_preserves_compound_commands(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "  command = python -m gftools.builder.jobrunner cmd /c fontmake -o ttf $in\n"
                "  command = python -m gftools.builder.jobrunner cmd /c gftools-fix-font -o $out $in\n"
                "  command = cmd /c gftools-gen-stat --inplace --src $src -- $in && $\n"
                "    echo. > $out\n"
                "  command = cmd /c fontmake -o ttf $in && echo done\n"
                "  command = python -m gftools.builder.jobrunner cmd /c gftools-autohint -o $out $in\n"
                "  command = python -m gftools.builder.jobrunner cmd /c fonttools ttLib.woff2 compress -o $out $in\n"
                "  command = cmd /c copy $in $out\n",
                encoding="utf-8",
            )
            _use_windows_module_launcher(graph, r"C:\Program Files\Python\python.exe")
            updated = graph.read_text(encoding="utf-8")
            self.assertIn(r'"C:\Program Files\Python\python.exe" -m fontmake', updated)
            self.assertIn(
                r'"C:\Program Files\Python\python.exe" -m gftools.scripts.fix_font',
                updated,
            )
            # STAT compound command rewritten to shell-free stamp runner (no literal && passed to gen_stat)
            self.assertIn(
                r'"C:\Program Files\Python\python.exe" -m scripts.pipeline.compiler.stat_stamp '
                "--gen-stat-stamp $out -- --inplace --src $src -- $in",
                updated,
            )
            self.assertNotIn("gen_stat --inplace --src $src -- $in &&", updated)
            # Other compound shell commands keep cmd /c intact
            self.assertIn(
                r'cmd /c "C:\Program Files\Python\python.exe" -m fontmake -o ttf $in && echo done',
                updated,
            )
            self.assertIn("cmd /c copy $in $out", updated)

    def test_windows_compound_command_with_extra_quotes_uses_cmd_s_c(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                '  command = cmd /c fontmake --filter "foo::Bar" -o ttf $in && echo done\n',
                encoding="utf-8",
            )
            _use_windows_module_launcher(graph, r"C:\Program Files\Python\python.exe")
            updated = graph.read_text(encoding="utf-8")
            self.assertIn(
                r'cmd /s /c ""C:\Program Files\Python\python.exe" -m fontmake --filter "foo::Bar" -o ttf $in && echo done"',
                updated,
            )

    def test_annotate_ninja_descriptions_and_select_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "rule buildVariable\n"
                "  command = fontmake -o variable\n"
                "  description = buildVariable\n"
                "rule instantiateUfo\n"
                "  command = fontmake -o ufo\n"
                "  description = instantiateUfo\n"
                "rule buildTTF\n"
                "  command = fontmake -o ttf\n"
                "  description = buildTTF\n"
                "rule fix\n"
                "  command = gftools-fix-font\n"
                "  description = fix\n"
                "rule buildSTAT-postprocess\n"
                "  command = gftools-gen-stat\n"
                "build /tmp/vf1: buildVariable MapleMono.designspace\n"
                "build out/variable/MapleMono[wght].ttf: fix /tmp/vf1\n"
                "build /tmp/stat.buildStatstamp: buildSTAT-postprocess out/variable/MapleMono[wght].ttf\n"
                "build instance_ufos/MapleMono-Regular.ufo.json: instantiateUfo MapleMono.designspace\n"
                "  instance_name = Maple Mono Regular\n"
                "build instance_ufos/MapleMono-Bold.ufo.json: instantiateUfo MapleMono.designspace\n"
                "  instance_name = Maple Mono Bold\n"
                "build /tmp/ttf1: buildTTF instance_ufos/MapleMono-Regular.ufo.json\n"
                "build out/ttf/MapleMono-Regular.ttf: fix /tmp/ttf1\n"
                "build /tmp/ttf2: buildTTF instance_ufos/MapleMono-Bold.ufo.json\n"
                "build out/ttf/MapleMono-Bold.ttf: fix /tmp/ttf2\n",
                encoding="utf-8",
            )
            counts = _annotate_ninja_descriptions(graph)
            self.assertEqual(counts["instantiateUfo"], 2)
            annotated = graph.read_text(encoding="utf-8")
            self.assertIn("maple_desc = buildTTF (TTF: MapleMono-Regular)", annotated)
            self.assertIn(
                "maple_desc = instantiateUfo (UFO: Maple Mono Regular)", annotated
            )
            self.assertIn("maple_desc = buildStat (Variable: STAT)", annotated)

            targets = _select_ninja_targets(
                annotated,
                build_formats=("variable", "ttf"),
                target_styles=("Regular",),
            )
            self.assertEqual(
                targets,
                ["/tmp/stat.buildStatstamp", "out/ttf/MapleMono-Regular.ttf"],
            )

    def test_stream_command_reports_failure_exit_code_and_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError) as ctx:
                _stream_command(
                    [
                        sys.executable,
                        "-c",
                        "import sys; print('[1/2] step'); sys.exit(3)",
                    ],
                    cwd=Path(tmp),
                    env={},
                    label="ninja",
                )
            self.assertIn("exit code 3", str(ctx.exception))
            self.assertIn("[1/2] step", str(ctx.exception))

    def test_compile_fontmake_formats_routes_strictly_on_googlefonts_without_fallback(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = FontmakeBuildContext(
                temp_path=root,
                raw_variable_dir=root / "variable",
                raw_ttf_dir=root / "ttf",
                raw_otf_dir=root / "otf",
                sources=(
                    PreparedFontmakeSource(
                        "regular", str(root / "r.designspace"), (1020, -300)
                    ),
                ),
            )
            # Non-googlefonts builds always use Maple raw recipe
            with (
                patch(
                    "scripts.pipeline.compile.compile_googlefonts_provider"
                ) as provider,
                patch("scripts.pipeline.compile.compile_fontmake_branches") as raw_fn,
            ):
                route = compile_fontmake_formats(
                    ctx,
                    ("variable", "ttf"),
                    worker_budget=4,
                    googlefonts=False,
                )
                self.assertEqual(route, "gftools-raw-recipe")
                self.assertEqual(provider.call_count, 0)
                self.assertEqual(raw_fn.call_count, 2)

            # Explicit --googlefonts always uses official provider with no silent fallback
            with (
                patch(
                    "scripts.pipeline.compile.compile_googlefonts_provider"
                ) as provider,
                patch("scripts.pipeline.compile.compile_fontmake_branches") as raw_fn,
            ):
                route = compile_fontmake_formats(
                    ctx,
                    ("variable", "ttf"),
                    worker_budget=4,
                    googlefonts=True,
                )
                self.assertEqual(route, "gftools-official-provider")
                self.assertEqual(provider.call_count, 1)
                self.assertEqual(raw_fn.call_count, 0)
                req = provider.call_args.args[0]
                self.assertEqual(req.worker_budget, 4)
                self.assertTrue(req.production_names)

    def test_build_stat_and_fvar_config_from_designspaces_preserves_custom_weights(
        self,
    ) -> None:
        from fontTools.designspaceLib import (
            AxisDescriptor,
            DesignSpaceDocument,
            InstanceDescriptor,
        )

        doc = DesignSpaceDocument()
        doc.addAxis(
            AxisDescriptor(
                tag="wght",
                name="Weight",
                minimum=100,
                default=350,
                maximum=800,
                map=[(100, 100.0), (350, 400.0), (650, 700.0), (800, 800.0)],
            )
        )
        for style_name, design_w in (
            ("Thin", 100),
            ("Regular", 400),
            ("Bold", 700),
            ("ExtraBold", 800),
        ):
            doc.addInstance(
                InstanceDescriptor(
                    familyName="Maple Mono",
                    styleName=style_name,
                    location={"Weight": design_w},
                )
            )
        stat_cfg = _build_stat_config_from_designspaces({"regular": doc})
        wght_vals = stat_cfg["MapleMono[wght].ttf"][0]["values"]
        reg_entry = next(v for v in wght_vals if v["name"] == "Regular")
        bold_entry = next(v for v in wght_vals if v["name"] == "Bold")
        self.assertEqual(
            reg_entry, {"name": "Regular", "value": 350, "linkedValue": 650, "flags": 2}
        )
        self.assertEqual(bold_entry, {"name": "Bold", "value": 650})

        fvar_cfg = _build_fvar_instances_from_designspaces({"regular": doc})
        self.assertEqual(
            fvar_cfg["MapleMono[wght].ttf"],
            [
                {"name": "Thin", "coordinates": {"wght": 100}},
                {"name": "Regular", "coordinates": {"wght": 350}},
                {"name": "Bold", "coordinates": {"wght": 650}},
                {"name": "ExtraBold", "coordinates": {"wght": 800}},
            ],
        )

    def test_select_ninja_targets_handles_spaces_windows_drives_and_fails_on_missing(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "rule instantiateUfo\n"
                "  command = fontmake -o ufo\n"
                "  description = instantiateUfo\n"
                "rule buildTTF\n"
                "  command = fontmake -o ttf\n"
                "  description = buildTTF\n"
                "rule fix\n"
                "  command = gftools-fix-font\n"
                "  description = fix\n"
                "build D$:\\my$ worktree\\tmp1: buildTTF instance_ufos\\MapleMono-Regular.ufo.json\n"
                "build D$:\\my$ worktree\\out/ttf\\MapleMono-Regular.ttf: fix D$:\\my$ worktree\\tmp1\n"
                "build D$:\\my$ worktree\\tmp2: buildTTF instance_ufos\\MapleMono-Italic.ufo.json\n"
                "build D$:\\my$ worktree\\out/ttf\\MapleMono-Italic.ttf: fix D$:\\my$ worktree\\tmp2\n",
                encoding="utf-8",
            )
            _annotate_ninja_descriptions(graph)
            annotated = graph.read_text(encoding="utf-8")
            self.assertIn("maple_desc = buildTTF (TTF: MapleMono-Regular)", annotated)
            targets = _select_ninja_targets(
                annotated,
                build_formats=("ttf",),
                target_styles=("Regular", "Italic"),
            )
            self.assertEqual(
                targets,
                [
                    r"D:\my worktree\out/ttf\MapleMono-Regular.ttf",
                    r"D:\my worktree\out/ttf\MapleMono-Italic.ttf",
                ],
            )
            with self.assertRaises(RuntimeError):
                _select_ninja_targets(
                    annotated,
                    build_formats=("ttf",),
                    target_styles=("Regular", "Bold"),
                )

    def test_annotate_ninja_descriptions_handles_multiline_build_continuations(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "rule instantiateUfo\n"
                "  command = fontmake -o ufo\n"
                "  description = instantiateUfo\n"
                "rule buildTTF\n"
                "  command = fontmake -o ttf\n"
                "  description = buildTTF\n"
                "rule fix\n"
                "  command = gftools-fix-font\n"
                "  description = fix\n"
                "build $\n"
                "    instance_ufos/MapleMono-Regular.ufo.json: instantiateUfo $\n"
                "    MapleMono.designspace\n"
                "  instance_name = Maple Mono Regular\n"
                "build /tmp/MapleMono-Regular.ttf: buildTTF $\n"
                "    instance_ufos/MapleMono-Regular.ufo.json\n"
                "build out/ttf/MapleMono-Regular.ttf: fix /tmp/MapleMono-Regular.ttf\n",
                encoding="utf-8",
            )
            _annotate_ninja_descriptions(graph)
            lines = graph.read_text(encoding="utf-8").splitlines()
            # Ensure maple_desc never breaks a trailing-$ continuation line.
            for idx, line in enumerate(lines[:-1]):
                if line.endswith("$"):
                    self.assertFalse(lines[idx + 1].strip().startswith("maple_desc ="))
            annotated = "\n".join(lines)
            self.assertIn(
                "maple_desc = instantiateUfo (UFO: Maple Mono Regular)", annotated
            )
            # Intermediate /tmp/MapleMono-Regular.ttf must not be selected as final target.
            targets = _select_ninja_targets(
                annotated,
                build_formats=("ttf",),
                target_styles=("Regular",),
            )
            self.assertEqual(targets, ["out/ttf/MapleMono-Regular.ttf"])

    def test_build_stat_config_uses_user_space_coordinates_and_family_name(
        self,
    ) -> None:
        from fontTools.designspaceLib import (
            AxisDescriptor,
            DesignSpaceDocument,
            InstanceDescriptor,
        )

        doc = DesignSpaceDocument()
        axis = AxisDescriptor(
            name="Weight",
            tag="wght",
            minimum=100,
            default=400,
            maximum=800,
            map=[(100, 100), (200, 210), (400, 400), (700, 680), (800, 800)],
        )
        doc.addAxis(axis)
        for style, design_w in (("ExtraLight", 210), ("Regular", 400), ("Bold", 680)):
            inst = InstanceDescriptor(
                familyName="Custom Mono",
                styleName=style,
                location={"Weight": design_w},
            )
            doc.addInstance(inst)

        stat_cfg = _build_stat_config_from_designspaces({"regular": doc})
        values = stat_cfg["CustomMono[wght].ttf"][0]["values"]
        self.assertEqual(values[0]["value"], 200)
        self.assertEqual(values[1]["value"], 400)
        self.assertEqual(values[1]["linkedValue"], 700)
        self.assertEqual(values[2]["value"], 700)

    def test_rewrite_stat_postprocess_rules_rewrites_fvar_instances_with_spaces(
        self,
    ) -> None:
        sample = (
            "rule buildFvarInstances\n"
            "  command = cmd /c gftools-add-fvar-instances $in $args --output $out $stamp\n"
            "build /tmp/my$ dir/tmp1.buildFvarstamp: buildFvarInstances $\n"
            "    out/variable/MapleMono[wght].ttf\n"
            "  stamp =  && touch /tmp/my dir/tmp1.buildFvarstamp\n"
            "  args = --config /tmp/my dir/config.yaml\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            graph_posix = Path(tmp) / "posix.ninja"
            graph_posix.write_text(sample, encoding="utf-8")
            _rewrite_stat_postprocess_rules(
                graph_posix, "/opt/my python/bin/python", is_windows=False
            )
            posix_out = graph_posix.read_text(encoding="utf-8")
            self.assertIn("--gen-fvar-stamp", posix_out)
            self.assertNotIn("&& touch", posix_out)

            graph_win = Path(tmp) / "win.ninja"
            graph_win.write_text(
                sample.replace("/tmp/my dir/", "D:\\my dir\\"), encoding="utf-8"
            )
            _rewrite_stat_postprocess_rules(
                graph_win, r"C:\Program Files\Python\python.exe", is_windows=True
            )
            win_out = graph_win.read_text(encoding="utf-8")
            self.assertIn("--gen-fvar-stamp", win_out)
            self.assertNotIn("&& touch", win_out)

    def test_postprocess_static_font_strips_stray_gasp_and_prep_from_otf(self) -> None:
        from typing import Any

        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.t2CharStringPen import T2CharStringPen
        from fontTools.ttLib import newTable
        from fontTools.ttLib.tables import ttProgram

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
            runtime_context = make_runtime_context(root)
            src = root / "raw" / "MapleMono-Regular.otf"
            src.parent.mkdir(parents=True, exist_ok=True)
            fb = FontBuilder(1000, isTTF=False)
            fb.setupGlyphOrder([".notdef", "H"])
            fb.setupCharacterMap({ord("H"): "H"})
            pen = T2CharStringPen(600, None)
            pen.moveTo((100, 0))
            pen.lineTo((100, 700))
            pen.lineTo((500, 700))
            pen.lineTo((500, 0))
            pen.closePath()
            cs_a = pen.getCharString()
            cs_nd = T2CharStringPen(600, None).getCharString()
            fb.setupCFF(
                psName="MapleMono-Regular",
                fontInfo={"FullName": "Maple Mono Regular", "FamilyName": "Maple Mono"},
                charStringsDict={".notdef": cs_nd, "H": cs_a},
                privateDict={},
            )
            fb.setupHorizontalMetrics({".notdef": (600, 0), "H": (600, 100)})
            fb.setupHorizontalHeader(ascent=800, descent=-200)
            fb.setupNameTable({"familyName": "Maple Mono", "styleName": "Regular"})
            fb.setupOS2(version=4, usWeightClass=400, fsSelection=0xC0)
            fb.setupPost(italicAngle=0.0)
            font = fb.font
            gasp: Any = newTable("gasp")
            gasp.gaspRange = {0xFFFF: 0x000F}
            font["gasp"] = gasp
            prep: Any = newTable("prep")
            prep.program = ttProgram.Program()
            prep.program.fromBytecode(b"\xb8\x01\xff\x85\xb0\x04\x8d")
            font["prep"] = prep
            font.save(src)
            font.close()

            out_path = postprocess_static_font(
                src,
                root / "out",
                font_config,
                runtime_context,
            )
            reloaded = load_font(out_path)
            try:
                self.assertNotIn("gasp", reloaded)
                self.assertNotIn("prep", reloaded)
            finally:
                reloaded.close()

    def test_order_fvar_after_stat_stamps_executes_stat_before_fvar_parallel_and_incremental(
        self,
    ) -> None:
        import subprocess
        import time

        with tempfile.TemporaryDirectory(prefix="maple stat race ") as tmp:
            root = Path(tmp)
            out_var = root / "out" / "variable"
            out_var.mkdir(parents=True)
            upright_vf = out_var / "MapleMono[wght].ttf"
            italic_vf = out_var / "MapleMono-Italic[wght].ttf"
            upright_vf.write_text("RAW", encoding="utf-8")
            italic_vf.write_text("RAW", encoding="utf-8")

            worker = root / "worker.py"
            worker.write_text(
                "import sys, time\n"
                "from pathlib import Path\n"
                "mode, stamp = sys.argv[1], Path(sys.argv[2])\n"
                "targets = [Path(p) for p in sys.argv[3:]]\n"
                "if mode == 'stat':\n"
                "    time.sleep(0.15)\n"
                "    for t in targets:\n"
                "        cur = t.read_text()\n"
                "        if '+STAT' not in cur:\n"
                "            t.write_text(cur + '+STAT')\n"
                "elif mode == 'fvar':\n"
                "    for t in targets:\n"
                "        cur = t.read_text()\n"
                "        if '+STAT' not in cur:\n"
                "            raise SystemExit(f'RACE: fvar ran before STAT on {t}: {cur}')\n"
                "        t.write_text(cur + '+FVAR')\n"
                "stamp.parent.mkdir(parents=True, exist_ok=True)\n"
                "stamp.write_text('ok')\n",
                encoding="utf-8",
            )

            py = subprocess.list2cmdline([sys.executable]).replace("$", "$$")
            wk = subprocess.list2cmdline([str(worker)]).replace("$", "$$")
            stat_stamp = "stamps/my$ dir/family.buildStatstamp"
            up_stamp = "stamps/my$ dir/upright.buildFvarInstancesstamp"
            it_stamp = "stamps/my$ dir/italic.buildFvarInstancesstamp"

            graph_text = (
                f"rule buildSTAT-postprocess\n"
                f"  command = {py} {wk} stat $out $in\n"
                f"rule buildFvarInstances\n"
                f"  command = {py} {wk} fvar $out $in\n"
                f"build {up_stamp}: buildFvarInstances $\n"
                f"    out/variable/MapleMono[wght].ttf\n"
                f"build {stat_stamp}: buildSTAT-postprocess $\n"
                f"    out/variable/MapleMono[wght].ttf $\n"
                f"    out/variable/MapleMono-Italic[wght].ttf\n"
                f"build {it_stamp}: buildFvarInstances $\n"
                f"    out/variable/MapleMono-Italic[wght].ttf | {stat_stamp}\n"
            )
            graph = root / "build.ninja"
            graph.write_text(graph_text, encoding="utf-8")

            _order_fvar_after_stat_stamps(graph)
            rewritten = graph.read_text(encoding="utf-8")
            # Upright gets order-only dep; italic keeps existing implicit dep without duplication
            self.assertIn(
                f"out/variable/MapleMono[wght].ttf || {stat_stamp}", rewritten
            )
            self.assertEqual(rewritten.count(stat_stamp), 3)

            # Idempotent on second call
            _order_fvar_after_stat_stamps(graph)
            self.assertEqual(graph.read_text(encoding="utf-8"), rewritten)

            # Real parallel Ninja execution must run STAT before both upright & italic fvar
            targets = [
                "stamps/my dir/upright.buildFvarInstancesstamp",
                "stamps/my dir/italic.buildFvarInstancesstamp",
                "stamps/my dir/family.buildStatstamp",
            ]
            run1 = subprocess.run(
                [sys.executable, "-m", "ninja", "-j4", *targets],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(run1.returncode, 0, run1.stdout + run1.stderr)
            self.assertEqual(upright_vf.read_text(encoding="utf-8"), "RAW+STAT+FVAR")
            self.assertEqual(italic_vf.read_text(encoding="utf-8"), "RAW+STAT+FVAR")

            # Incremental rebuild requesting only upright fvar after VF update still runs STAT first
            time.sleep(0.05)
            upright_vf.write_text("RAW2", encoding="utf-8")
            italic_vf.write_text("RAW2", encoding="utf-8")
            (root / "stamps" / "my dir" / "family.buildStatstamp").unlink()
            run2 = subprocess.run(
                [sys.executable, "-m", "ninja", "-j4", targets[0]],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(run2.returncode, 0, run2.stdout + run2.stderr)
            self.assertEqual(upright_vf.read_text(encoding="utf-8"), "RAW2+STAT+FVAR")
            self.assertEqual(italic_vf.read_text(encoding="utf-8"), "RAW2+STAT")

            # Follow-up italic fvar incremental build reuses up-to-date STAT without re-running it
            run3 = subprocess.run(
                [sys.executable, "-m", "ninja", "-j4", targets[1]],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(run3.returncode, 0, run3.stdout + run3.stderr)
            self.assertEqual(italic_vf.read_text(encoding="utf-8"), "RAW2+STAT+FVAR")

            # No-STAT graph and cyclic graph are handled safely without error or cycle
            no_stat_graph = root / "no_stat.ninja"
            no_stat_text = (
                "rule buildFvarInstances\n"
                "  command = echo $in\n"
                "build a.stamp: buildFvarInstances out/variable/MapleMono[wght].ttf\n"
            )
            no_stat_graph.write_text(no_stat_text, encoding="utf-8")
            _order_fvar_after_stat_stamps(no_stat_graph)
            self.assertEqual(no_stat_graph.read_text(encoding="utf-8"), no_stat_text)

    def test_strip_implicit_ufo_filters_removes_only_standalone_ellipsis_pair(
        self,
    ) -> None:
        self.assertEqual(
            _strip_implicit_ufo_filter_arg(
                "--filter ...  --filter FlattenComponentsFilter "
                '--filter "scripts.font_ops.transform::SmartWidthThickenFilter(target_width=500,original_ref_width=600)" '
                '--filter "Custom...Filter" --output "C:\\my dir\\out...font.ttf"'
            ),
            "--filter FlattenComponentsFilter "
            '--filter "scripts.font_ops.transform::SmartWidthThickenFilter(target_width=500,original_ref_width=600)" '
            '--filter "Custom...Filter" --output "C:\\my dir\\out...font.ttf"',
        )

        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "rule buildVariable\n"
                "  command = python -m gftools.builder.jobrunner fontmake -o variable $in $args\n"
                "rule fix\n"
                "  command = python -m gftools.builder.jobrunner gftools-fix-font -o $out $args $in\n"
                "build out/variable/MapleMono[wght].ttf: buildVariable MapleMono.designspace\n"
                "  args = --filter ...  --filter FlattenComponentsFilter --filter $\n"
                "      DecomposeTransformedComponentsFilter --production-names --filter $\n"
                '      "scripts.font_ops.transform::SmartWidthThickenFilter(target_width=500,original_ref_width=600)"\n'
                "build out/fixed.ttf: fix out/variable/MapleMono[wght].ttf\n"
                "  args = --filter ... --keep-me\n",
                encoding="utf-8",
            )
            _strip_implicit_ufo_filters_from_graph(graph)
            out = graph.read_text(encoding="utf-8")
            self.assertNotIn("--filter ...  --filter FlattenComponentsFilter", out)
            self.assertIn("--filter FlattenComponentsFilter", out)
            self.assertIn("--filter DecomposeTransformedComponentsFilter", out)
            self.assertIn(
                '--filter "scripts.font_ops.transform::SmartWidthThickenFilter(target_width=500,original_ref_width=600)"',
                out,
            )
            # Non-fontmake rule args are untouched
            self.assertIn("  args = --filter ... --keep-me", out)

    def test_windows_cmd_quoting_handles_unexpanded_args_parens_and_jobrunner(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "build.ninja"
            graph.write_text(
                "rule directCmd\n"
                "  command = cmd /c fontmake $args $stamp\n"
                "rule jobrunnerCmd\n"
                "  command = python -m gftools.builder.jobrunner cmd /c fontmake $args $stamp\n"
                "build out/a.ttf: directCmd source.ufo\n"
                "  stamp = && touch a.stamp\n"
                "build out/b.ttf: jobrunnerCmd source.ufo\n"
                "  stamp = && touch b.stamp\n",
                encoding="utf-8",
            )
            _use_windows_module_launcher(
                graph, r"C:\Program Files (x86)\Python\python.exe"
            )
            out = graph.read_text(encoding="utf-8")
            self.assertIn(
                '  command = cmd /s /c ""C:\\Program Files (x86)\\Python\\python.exe" -m fontmake $args $stamp"',
                out,
            )
            self.assertIn(
                '  command = python -m gftools.builder.jobrunner cmd /c "C:\\Program Files (x86)\\Python\\python.exe" -m fontmake $args $stamp',
                out,
            )


if __name__ == "__main__":
    unittest.main()
