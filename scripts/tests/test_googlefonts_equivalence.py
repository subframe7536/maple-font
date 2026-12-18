from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import cast

from scripts.compare_gftools import compare_font_pair
from scripts.config.cli import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.config.runtime import BuildRuntimeContext
from scripts.font_ops.designspace import materialize_prepared_source
from scripts.font_ops.fonttools import MetaTable, load_font
from scripts.font_ops.glyphs import FontmakeBranchJob, compile_fontmake_branches
from scripts.pipeline.base import (
    VariablePostprocessJob,
    postprocess_static_font,
    postprocess_variable_font_job,
)
from scripts.pipeline.cache import StageCacheTracker
from scripts.pipeline.plan import BuildPlan
from scripts.tests.pipeline_fixtures import make_runtime_context
from scripts.tests.test_font_generation import (
    prepare_glyphs_fixture,
    write_glyphs_fixture,
)
from scripts.tests.test_font_ops_metadata import _build_ribbi_test_font


def _resolve_cli(
    argv: list[str], project_root: Path
) -> tuple[BuildPlan, StageCacheTracker]:
    resolver = BuildConfigResolver(project_root=project_root, version_tag="v8.0b4")
    config = resolver.resolve(parse_args(argv))
    runtime = BuildRuntimeContext.from_config(config)
    runtime.src_dir = str(project_root / "sources")
    plan = BuildPlan.from_config(config)
    tracker = StageCacheTracker(config, runtime, plan)
    return plan, tracker


class GoogleFontsEquivalenceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[2]

    def test_googlefonts_output_plan_matches_explicit_selection_with_isolated_route_cache(
        self,
    ) -> None:
        gf_plan, gf_tracker = _resolve_cli(["--googlefonts"], self.repo_root)
        explicit_plan, explicit_tracker = _resolve_cli(
            ["--format", "variable,ttf,otf", "--no-hinted", "--no-nf"],
            self.repo_root,
        )

        # Output plans match exactly: only Variable, TTF, OTF; no WOFF2/AutoHint/NF/CJK.
        self.assertEqual(gf_plan, explicit_plan)
        self.assertEqual(
            gf_plan.requested_stages(gf_tracker.font_config),
            ["variable", "ttf", "otf"],
        )
        self.assertFalse(gf_plan.build_autohint)
        self.assertFalse(gf_plan.expose_ttf_autohint)
        self.assertFalse(gf_plan.build_woff2)
        self.assertFalse(gf_plan.build_nerd_font)
        self.assertFalse(gf_plan.build_nerd_font_variable)
        self.assertIsNone(gf_plan.cjk_mode)

        # Only explicit --googlefonts uses the official provider; explicit --format uses raw.
        gf_id = gf_tracker.current_build_identity()
        explicit_id = explicit_tracker.current_build_identity()
        self.assertEqual(gf_id["compiler_route"], "gftools-official-provider")
        self.assertEqual(explicit_id["compiler_route"], "gftools-raw-recipe")
        self.assertNotEqual(gf_id, explicit_id)
        self.assertEqual(
            {k: v for k, v in gf_id.items() if k != "compiler_route"},
            {k: v for k, v in explicit_id.items() if k != "compiler_route"},
        )

    def test_qa_flag_is_independent_of_recipe_and_preserves_cache_reuse(self) -> None:
        _, gf_tracker = _resolve_cli(["--googlefonts"], self.repo_root)
        _, gf_qa_tracker = _resolve_cli(["--googlefonts", "--qa"], self.repo_root)
        _, raw_tracker = _resolve_cli(
            ["--format", "variable,ttf,otf", "--no-hinted", "--no-nf"],
            self.repo_root,
        )
        _, raw_qa_tracker = _resolve_cli(
            ["--format", "variable,ttf,otf", "--no-hinted", "--no-nf", "--qa"],
            self.repo_root,
        )
        _, standalone_qa_tracker = _resolve_cli(["--qa"], self.repo_root)

        self.assertEqual(
            gf_qa_tracker.current_build_identity()["compiler_route"],
            "gftools-official-provider",
        )
        self.assertEqual(
            gf_tracker.current_build_identity(),
            gf_qa_tracker.current_build_identity(),
        )
        for stage in ("variable", "ttf", "otf"):
            self.assertEqual(
                gf_tracker.stage_cache_identity(stage, []),
                gf_qa_tracker.stage_cache_identity(stage, []),
            )

        self.assertEqual(
            raw_qa_tracker.current_build_identity()["compiler_route"],
            "gftools-raw-recipe",
        )
        self.assertEqual(
            standalone_qa_tracker.current_build_identity()["compiler_route"],
            "gftools-raw-recipe",
        )
        self.assertEqual(
            raw_tracker.current_build_identity(),
            raw_qa_tracker.current_build_identity(),
        )

    def test_googlefonts_preserves_customizations_identically_to_explicit_selection(
        self,
    ) -> None:
        custom_flags = [
            "--normal",
            "--no-liga",
            "--width",
            "slim",
            "--line-height",
            "1.1",
            "--feat",
            "cv01",
            "--least-styles",
        ]
        gf_plan, gf_tracker = _resolve_cli(
            ["--googlefonts", *custom_flags], self.repo_root
        )
        explicit_plan, explicit_tracker = _resolve_cli(
            ["--format", "variable,ttf,otf", "--no-hinted", "--no-nf", *custom_flags],
            self.repo_root,
        )

        self.assertEqual(gf_plan, explicit_plan)
        self.assertEqual(
            gf_tracker.current_build_identity()["compiler_route"],
            "gftools-official-provider",
        )
        self.assertEqual(
            explicit_tracker.current_build_identity()["compiler_route"],
            "gftools-raw-recipe",
        )
        self.assertEqual(
            gf_tracker.font_config.family_name,
            explicit_tracker.font_config.family_name,
        )
        self.assertEqual(gf_tracker.font_config.width, "slim")
        self.assertTrue(gf_tracker.font_config.feature.normal)
        self.assertFalse(gf_tracker.font_config.enable_ligature)

    def test_static_cjk_disables_production_names_while_non_cjk_enables_them(
        self,
    ) -> None:
        _, gf_tracker = _resolve_cli(["--googlefonts"], self.repo_root)
        _, explicit_tracker = _resolve_cli(
            ["--format", "variable,ttf,otf", "--no-hinted", "--no-nf"],
            self.repo_root,
        )
        _, cjk_static_tracker = _resolve_cli(
            ["--format", "ttf", "--no-nf", "--cjk", "cn"],
            self.repo_root,
        )

        self.assertTrue(gf_tracker.current_build_identity()["production_names"])
        self.assertTrue(explicit_tracker.current_build_identity()["production_names"])
        self.assertFalse(
            cjk_static_tracker.current_build_identity()["production_names"]
        )

    def test_postprocess_static_and_variable_match_between_alias_and_explicit(
        self,
    ) -> None:
        resolver = BuildConfigResolver(
            project_root=self.repo_root, version_tag="v8.0b4"
        )
        alias_cfg = resolver.resolve(parse_args(["--googlefonts"]))
        explicit_cfg = resolver.resolve(
            parse_args(["--format", "variable,ttf,otf", "--no-hinted", "--no-nf"])
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Static TTF equivalence
            raw_ttf = root / "raw" / "MapleMono-Regular.ttf"
            font = _build_ribbi_test_font(
                raw_ttf,
                italic_angle_deg=0.0,
                fs_selection=0xC0,
                mac_style=0x00,
                weight_class=400,
            )
            font.close()

            alias_out = postprocess_static_font(
                raw_ttf, root / "alias_ttf", alias_cfg, make_runtime_context(root / "a")
            )
            explicit_out = postprocess_static_font(
                raw_ttf,
                root / "explicit_ttf",
                explicit_cfg,
                make_runtime_context(root / "e"),
            )
            diff_ttf = compare_font_pair(alias_out, explicit_out)
            self.assertTrue(diff_ttf["identical_semantics"], diff_ttf["diffs"])

            loaded_ttf = load_font(explicit_out)
            try:
                self.assertEqual(
                    dict(cast("MetaTable", loaded_ttf["meta"]).data),
                    {"dlng": "Latn", "slng": "Latn, Cyrl, Grek"},
                )
                self.assertIn("prep", loaded_ttf)
                self.assertEqual(loaded_ttf["gasp"].gaspRange, {0xFFFF: 15})
            finally:
                loaded_ttf.close()

            # 2. Variable TTF equivalence
            glyphs_src = root / "Fixture.glyphs"
            write_glyphs_fixture(
                glyphs_src,
                {
                    ".notdef": ("Thin", "Regular", "ExtraBold"),
                    "H": ("Thin", "Regular", "ExtraBold"),
                },
            )
            prepared = prepare_glyphs_fixture(glyphs_src, "regular")
            ds_path = materialize_prepared_source(prepared, root / "prepared")
            raw_vf = root / "raw" / "regular.ttf"
            compile_fontmake_branches(
                [FontmakeBranchJob(ds_path, "variable", raw_vf, production_names=True)]
            )

            alias_vf = postprocess_variable_font_job(
                VariablePostprocessJob(
                    str(raw_vf), "regular", alias_cfg, make_runtime_context(root / "av")
                )
            )
            explicit_vf = postprocess_variable_font_job(
                VariablePostprocessJob(
                    str(raw_vf),
                    "regular",
                    explicit_cfg,
                    make_runtime_context(root / "ev"),
                )
            )
            diff_vf = compare_font_pair(alias_vf, explicit_vf)
            self.assertTrue(diff_vf["identical_semantics"], diff_vf["diffs"])


if __name__ == "__main__":
    unittest.main()
