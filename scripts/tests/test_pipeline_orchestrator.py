from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.config.cli import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.pipeline.plan import BuildPlan, CJKTarget
from scripts.pipeline.session import BuildSession, ExecutionPlan
from scripts.pipeline.stages.derived import build_derived_stage
from scripts.tests.pipeline_fixtures import (
    make_builtin_entry,
    make_font_config,
    make_runtime_context,
)
from scripts.utils.process import SynchronousExecutor


class BuildPlanResolutionTest(unittest.TestCase):
    def test_single_worker_derived_stages_run_inline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = make_font_config()
            config.metrics.pool_size = 1
            config.behavior.formats = ["woff2", "ttf-autohint"]
            config.nerd_font.enable = False
            runtime = make_runtime_context(Path(tmp))
            session = BuildSession(config, runtime)
            execution = ExecutionPlan((), True, runtime, frozenset())
            with (
                patch(
                    "scripts.pipeline.stages.derived.ThreadPoolExecutor",
                    side_effect=AssertionError,
                ),
                patch("scripts.pipeline.stages.derived.build_hinted_fonts") as hinted,
                patch("scripts.pipeline.stages.derived.build_woff2_fonts") as woff,
                patch.object(session.cache, "mark_stage_rebuilt"),
            ):
                build_derived_stage(session, execution, SynchronousExecutor())
                hinted.assert_called_once()
                woff.assert_called_once()

    def resolve_plan(
        self,
        args: list[str],
        config_data: dict | None = None,
    ) -> BuildPlan:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text(
                json.dumps(config_data or {}),
                encoding="utf-8",
            )
            config = BuildConfigResolver(project_root=root).resolve(parse_args(args))
            return BuildPlan.from_config(config)

    def test_cli_and_config_resolve_to_expected_build_plans(self) -> None:
        cases = (
            (
                ["--debug"],
                {},
                BuildPlan(
                    target_styles=["Regular", "Italic"],
                    required_base_formats=("variable", "ttf"),
                    build_woff2=False,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode=None,
                    cleanup_base_static=False,
                    archive=False,
                    requested_formats=("variable", "ttf", "otf"),
                    build_autohint=False,
                    expose_variable=True,
                    expose_ttf=True,
                    expose_ttf_autohint=False,
                    expose_otf=False,
                ),
            ),
            (
                ["--format", "woff2", "--no-nf", "--no-hinted"],
                {},
                BuildPlan(
                    target_styles=None,
                    required_base_formats=("ttf",),
                    build_woff2=True,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode=None,
                    cleanup_base_static=True,
                    archive=False,
                    requested_formats=("woff2",),
                    build_autohint=False,
                    expose_variable=False,
                    expose_ttf=False,
                    expose_ttf_autohint=False,
                    expose_otf=False,
                ),
            ),
            (
                ["--no-nf", "--no-hinted", "--archive"],
                {"formats": ["otf"]},
                BuildPlan(
                    target_styles=None,
                    required_base_formats=("otf",),
                    build_woff2=False,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode=None,
                    cleanup_base_static=True,
                    archive=True,
                    requested_formats=("otf",),
                    build_autohint=False,
                    expose_variable=False,
                    expose_ttf=False,
                    expose_ttf_autohint=False,
                    expose_otf=True,
                ),
            ),
            (
                ["--format", "ttf", "--least-styles", "--no-nf"],
                {},
                BuildPlan(
                    target_styles=["Regular", "Bold", "Italic", "BoldItalic"],
                    required_base_formats=("ttf",),
                    build_woff2=False,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode=None,
                    cleanup_base_static=False,
                    archive=False,
                    requested_formats=("ttf",),
                    build_autohint=False,
                    expose_variable=False,
                    expose_ttf=True,
                    expose_ttf_autohint=False,
                    expose_otf=False,
                ),
            ),
            (
                ["--cjk", "jp", "--cjk-variable", "--no-nf"],
                {"formats": ["otf"]},
                BuildPlan(
                    target_styles=None,
                    required_base_formats=("variable", "otf"),
                    build_woff2=False,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode="variable",
                    cjk_targets={
                        "jp-variable": CJKTarget(make_builtin_entry("jp"), "JP", False)
                    },
                    cleanup_base_static=True,
                    archive=False,
                    requested_formats=("otf",),
                    build_autohint=False,
                    expose_variable=False,
                    expose_ttf=False,
                    expose_ttf_autohint=False,
                    expose_otf=True,
                ),
            ),
            (
                ["--format", "variable", "--no-nf"],
                {},
                BuildPlan(
                    target_styles=None,
                    required_base_formats=("variable",),
                    build_woff2=False,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode=None,
                    cleanup_base_static=True,
                    archive=False,
                    requested_formats=("variable",),
                    build_autohint=False,
                    expose_variable=True,
                    expose_ttf=False,
                    expose_ttf_autohint=False,
                    expose_otf=False,
                ),
            ),
            (
                ["--format", "ttf-autohint", "--no-nf", "--no-hinted"],
                {},
                BuildPlan(
                    target_styles=None,
                    required_base_formats=("ttf",),
                    build_woff2=False,
                    build_nerd_font=False,
                    build_nerd_font_variable=False,
                    cjk_mode=None,
                    cleanup_base_static=True,
                    archive=False,
                    requested_formats=("ttf-autohint",),
                    build_autohint=True,
                    expose_variable=False,
                    expose_ttf=False,
                    expose_ttf_autohint=True,
                    expose_otf=False,
                ),
            ),
        )
        for args, config_data, expected in cases:
            with self.subTest(args=args, config_data=config_data):
                plan = self.resolve_plan(args, config_data)

                self.assertEqual(plan, expected)

        variable_plan = self.resolve_plan(
            ["--nf-variable", "--no-hinted", "--format", "otf"]
        )
        self.assertFalse(variable_plan.build_nerd_font)
        self.assertTrue(variable_plan.build_nerd_font_variable)
        self.assertEqual(variable_plan.required_base_formats, ("variable", "otf"))
        self.assertFalse(variable_plan.expose_variable)
        self.assertTrue(variable_plan.expose_otf)


if __name__ == "__main__":
    unittest.main()
