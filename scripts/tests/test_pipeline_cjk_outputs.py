from __future__ import annotations

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from fontTools.ttLib.tables.ttProgram import Program

from scripts.font_ops.fonttools import load_font, newTable
from scripts.pipeline.cache import (
    CACHE_SCHEMA,
)
from scripts.pipeline.cjk_outputs import (
    CJKStaticMergeJob,
    _merge_cjk_variable_font,
    cjk_static_base_profiles,
    merge_cached_cjk_static_font_job,
)
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.tests.cjk_font_fixtures import build_test_font
from scripts.tests.pipeline_fixtures import (
    make_custom_entry,
    make_font_config,
    make_runtime_context,
    write_test_font,
)
from scripts.utils.errors import BuildDependencyError


class PipelineCJKOutputsTest(unittest.TestCase):
    def test_vf_autohint_failure_does_not_publish_font(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            core, extra = root / "core.ttf", root / "cjk.ttf"
            core.touch()
            extra.touch()
            entry = make_custom_entry("CN")
            entry.common_options.variable_autohint = True
            with (
                patch("scripts.pipeline.cjk_outputs.load_font"),
                patch(
                    "scripts.pipeline.cjk_outputs.merge_vf",
                    return_value=(MagicMock(), [], 0),
                ),
                patch("scripts.pipeline.cjk_outputs._postprocess_cjk_variable_font"),
                patch(
                    "scripts.pipeline.cjk_outputs._update_cjk_variable_names",
                    return_value="MapleMono-CN",
                ),
                patch(
                    "scripts.pipeline.cjk_outputs.autohint_variable_han",
                    side_effect=BuildDependencyError("invalid hint output"),
                ),
                patch("scripts.pipeline.cjk_outputs.save_font_atomic") as publish,
                self.assertRaisesRegex(BuildDependencyError, "invalid hint output"),
            ):
                _merge_cjk_variable_font(
                    entry, make_font_config(), core, extra, root, False, "CN", None
                )
            publish.assert_not_called()

    def test_cached_static_merge_removes_extra_overlaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = make_custom_entry("JP")
            runtime_context = make_runtime_context(Path(tmp))
            font = MagicMock()
            job = CJKStaticMergeJob(
                entry=entry,
                style_compact="Regular",
                core_path="core.ttf",
                cjk_base_path="cjk-base.ttf",
                output_dir=tmp,
                font_config=make_font_config(),
                runtime_context=runtime_context,
                locale_suffix="JP",
            )

            with (
                patch(
                    "scripts.pipeline.cjk_outputs.merge_ttfonts", return_value=font
                ) as merge,
                patch(
                    "scripts.pipeline.cjk_outputs.postprocess_cjk_extended_static_font",
                    return_value="MapleMono-JP-Regular",
                ),
                patch("scripts.pipeline.cjk_outputs.save_font_atomic"),
            ):
                merge_cached_cjk_static_font_job(job)

            merge.assert_called_once_with(
                base_font_path="core.ttf",
                extra_font_path="cjk-base.ttf",
                remove_extra_overlaps=True,
            )
            font.close.assert_called_once()

    def test_cached_static_merge_preserves_existing_base_hints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            core_path, cjk_path = root / "core.ttf", root / "cjk.ttf"
            with build_test_font(
                core_path, glyph_order=[".notdef", "box"], box_width=350
            ) as core:
                glyphs = core.table("glyf")
                instructions = b"\xb0\x00\x2b"  # PUSHB 0; CALL
                program = Program()
                program.fromBytecode(instructions)
                glyphs["box"].program = program
                glyphs.glyphs["box.1"] = deepcopy(glyphs["box"])
                core.setGlyphOrder([*core.getGlyphOrder(), "box.1"])
                core.table("hmtx")["box.1"] = (600, 50)
                expected_tables = {
                    "fpgm": b"\xb0\x00\x2c\x2d",  # Define empty function 0.
                    "prep": b"\x18",  # RTG
                    "cvt ": b"\x00\x40",
                }
                for tag, data in expected_tables.items():
                    table = newTable(tag)
                    table.decompile(data, core)
                    core[tag] = table
                maxp = core.table("maxp")
                maxp.maxFunctionDefs = 1
                maxp.maxStackElements = 1
                maxp.maxSizeOfInstructions = len(instructions)
                core.save(core_path)
            with build_test_font(
                cjk_path, glyph_order=[".notdef", "cjk"], cjk_width=950
            ):
                pass

            config = make_font_config()
            config.feature.hinted = True
            config.behavior.apply_fea_file = True
            runtime_context = make_runtime_context(root)
            runtime_context.src_dir = tmp
            feature_path = Path(runtime_context.feature_file_path(False, True))
            feature_path.parent.mkdir()
            feature_path.write_text("languagesystem DFLT dflt;\n", encoding="utf-8")
            entry = make_custom_entry("CN")
            merge_cached_cjk_static_font_job(
                CJKStaticMergeJob(
                    entry=entry,
                    style_compact="Regular",
                    core_path=str(core_path),
                    cjk_base_path=str(cjk_path),
                    output_dir=tmp,
                    font_config=config,
                    runtime_context=runtime_context,
                    locale_suffix="NF-CN",
                )
            )

            with load_font(root / "MapleMono-NF-CN-Regular.ttf") as output:
                self.assertEqual(len(output.getGlyphOrder()), 3)
                cmap = output.getBestCmap() or {}
                self.assertEqual(set(cmap), {0x41, 0x4E00})
                glyphs = output.table("glyf")
                self.assertEqual(glyphs[cmap[0x41]].program.getBytecode(), instructions)
                self.assertFalse(glyphs[cmap[0x4E00]].program.getBytecode())
                for tag, expected in expected_tables.items():
                    self.assertEqual(output.getTableData(tag), expected, tag)

    def test_cjk_stage_invalidation_preserves_other_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fonts"
            root.mkdir()
            font_config = make_font_config()
            font_config.behavior.cache = True
            pipeline = MapleBuildPipeline(font_config, make_runtime_context(Path(tmp)))
            pipeline._cache_tracker._cache_record = {
                "schema": CACHE_SCHEMA,
                "stages": {
                    "jp-static": {"key": "old-jp"},
                    "cn-static": {"key": "keep-cn"},
                },
            }
            pipeline._invalidate_recorded_stage("jp-static")

            record = json.loads((root / "build-cache.json").read_text())
            self.assertEqual(record["stages"], {"cn-static": {"key": "keep-cn"}})

    def test_cjk_stage_paths_only_include_target_styles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font_config = make_font_config()
            font_config.behavior.debug = True
            font_config.cjk.entries = [make_custom_entry("JP")]
            runtime_context = make_runtime_context(Path(tmp))
            output_dir = Path(runtime_context.output_root) / "JP"
            write_test_font(output_dir / "MapleMono-JP-Regular.ttf")
            write_test_font(output_dir / "MapleMono-JP-Italic.ttf")
            write_test_font(output_dir / "MapleMono-JP-Bold.ttf")

            pipeline = MapleBuildPipeline(font_config, runtime_context)
            self.assertEqual(
                {path.name for path in pipeline._cjk_stage_paths("JP")},
                {"MapleMono-JP-Regular.ttf", "MapleMono-JP-Italic.ttf"},
            )

    def test_cjk_variable_stage_paths_only_include_current_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font_config = make_font_config()
            font_config.behavior.cjk_output_format = "variable"
            font_config.cjk.entries = [make_custom_entry("JP")]
            runtime_context = make_runtime_context(Path(tmp))
            output_dir = Path(runtime_context.output_root) / "Variable-JP"
            write_test_font(output_dir / "MapleMono-JP[wght].ttf")
            write_test_font(output_dir / "MapleMono-JP-Italic[wght].ttf")
            write_test_font(output_dir / "MapleMono-OLD[wght].ttf")

            pipeline = MapleBuildPipeline(font_config, runtime_context)
            self.assertEqual(
                {path.name for path in pipeline._cjk_stage_paths("JP")},
                {"MapleMono-JP[wght].ttf", "MapleMono-JP-Italic[wght].ttf"},
            )

    def test_cjk_cache_stages_split_locale_and_nf_profiles(self) -> None:
        runtime_context = make_runtime_context(Path("/tmp/maple-font-stage-test"))
        font_config = make_font_config()
        font_config.behavior.use_cjk_both = True
        font_config.cjk.entries = [make_custom_entry("HK"), make_custom_entry("JP")]
        runtime_context.is_nf_built = True
        pipeline = MapleBuildPipeline(font_config, runtime_context)

        self.assertEqual(
            [stage for stage, _entry, _locale in pipeline._cjk_stage_targets()],
            [
                "nf-hk-static",
                "hk-static",
                "nf-jp-static",
                "jp-static",
            ],
        )
        self.assertNotEqual(
            pipeline._stage_cache_identity("hk-static"),
            pipeline._stage_cache_identity("jp-static"),
        )

    def test_cjk_cache_record_uses_the_upstream_stage_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font_config = make_font_config()
            font_config.behavior.cache = True
            font_config.behavior.debug = True
            font_config.cjk.entries = [make_custom_entry("JP")]
            runtime_context = make_runtime_context(Path(tmp))
            pipeline = MapleBuildPipeline(font_config, runtime_context)
            paths = pipeline._cjk_stage_expected_paths("JP")
            for path in paths:
                write_test_font(path)

            pipeline._mark_stage_rebuilt("jp-static", paths)
            pipeline.write_cache_record()

            record = json.loads(
                (Path(runtime_context.output_root) / "build-cache.json").read_text()
            )
            self.assertEqual(
                record["stages"]["jp-static"]["key"],
                pipeline._stage_cache_identity("jp-static"),
            )

    def test_static_cjk_profiles_use_nfpropo_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime_context = make_runtime_context(Path(tmp))
            runtime_context.is_nf_built = True
            font_config = make_font_config()
            font_config.nerd_font.propo = True
            entry = make_custom_entry("HK")

            profiles = cjk_static_base_profiles(font_config, runtime_context, entry)

            self.assertEqual(
                [profile.output_locale for profile in profiles], ["NFPropo-HK"]
            )
            self.assertEqual(profiles[0].base_dir, runtime_context.output_nf)

    @staticmethod
    def _build_composite_base_font(
        path: Path,
        *,
        family_name: str = "Base",
        include_fullwidth_composite: bool = False,
        include_fullwidth_quote: bool = False,
    ) -> None:
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen

        builder = FontBuilder(1000, isTTF=True)
        glyphs = {".notdef": TTGlyphPen(None).glyph()}
        simple_glyphs: dict[str, list[tuple[int, int]]] = {
            "o": [(70, 0), (70, 500), (520, 500), (520, 0)],
            "A": [(65, 0), (65, 720), (530, 720), (530, 0)],
            "acute": [(200, 760), (200, 860), (320, 860), (320, 760)],
        }
        if include_fullwidth_quote:
            simple_glyphs["quotedblleft"] = [
                (200, 400),
                (200, 720),
                (420, 720),
                (420, 400),
            ]
        for name, pts in simple_glyphs.items():
            pen = TTGlyphPen(None)
            pen.moveTo(pts[0])
            for pt in pts[1:]:
                pen.lineTo(pt)
            pen.closePath()
            glyphs[name] = pen.glyph()

        comp_pen = TTGlyphPen(glyphs)
        comp_pen.addComponent("A", (1, 0, 0, 1, 0, 0))
        comp_pen.addComponent("acute", (1, 0, 0, 1, 0, 0))
        glyphs["Aacute"] = comp_pen.glyph()

        cmap = {
            ord("o"): "o",
            ord("A"): "A",
            0x0301: "acute",
            0x00C1: "Aacute",
        }
        metrics = {
            ".notdef": (600, 0),
            "o": (600, 70),
            "A": (600, 65),
            "acute": (0, 200),
            "Aacute": (600, 65),
        }
        if include_fullwidth_quote:
            cmap[0x201C] = "quotedblleft"
            metrics["quotedblleft"] = (1200, 200)
        if include_fullwidth_composite:
            # Fullwidth composite referencing a halfwidth component so decomposition would trigger.
            decomp_pen = TTGlyphPen(glyphs)
            decomp_pen.addComponent("A", (1, 0, 0, 1, 300, 0))
            glyphs["cjk.comp"] = decomp_pen.glyph()
            cmap[0x3001] = "cjk.comp"
            metrics["cjk.comp"] = (1200, 365)

        builder.setupGlyphOrder(list(glyphs))
        builder.setupCharacterMap(cmap)
        builder.setupGlyf(glyphs)
        builder.setupHorizontalMetrics(metrics)
        builder.setupHorizontalHeader(ascent=1020, descent=-300)
        builder.setupNameTable({"familyName": family_name, "styleName": "Regular"})
        builder.setupOS2(
            sTypoAscender=1020,
            sTypoDescender=-300,
            usWinAscent=1020,
            usWinDescent=300,
        )
        builder.setupPost()
        builder.save(path)

    @staticmethod
    def _build_composite_hinted_font(raw_path: Path, hinted_path: Path) -> None:
        from scripts.pipeline.base_fonts import build_mono_autohint

        comp_cfg = make_font_config()
        comp_cfg.metrics.ttfautohint_param = {"hint_composites": True}
        build_mono_autohint(raw_path, raw_path, hinted_path, comp_cfg)

    @staticmethod
    def _snapshot_font_geometry(font: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        glyf = font.table("glyf")
        hmtx = font.table("hmtx")
        glyph_state = {
            name: (
                glyf[name].isComposite(),
                list(glyf[name].coordinates)
                if not glyf[name].isComposite() and glyf[name].numberOfContours > 0
                else None,
                [
                    (c.glyphName, getattr(c, "x", None), getattr(c, "y", None))
                    for c in glyf[name].components
                ]
                if glyf[name].isComposite()
                else None,
                glyf[name].program.getBytecode()
                if getattr(glyf[name], "program", None) is not None
                else b"",
            )
            for name in font.getGlyphOrder()
        }
        return dict(hmtx.metrics), glyph_state

    def test_static_cjk_hinting_matrix_and_rehinting_compatibility(self) -> None:
        import freetype

        from scripts.font_ops.hinting import (
            autohint_static_fonts,
            has_ttfautohint_composite_bookkeeping,
        )
        from scripts.pipeline.base_fonts import build_mono_autohint

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_core = root / "core_raw.ttf"
            ordinary_hinted_core = root / "core_hinted.ttf"
            composite_hinted_core = root / "core_composite_hinted.ttf"
            cjk_path = root / "cjk.ttf"
            self._build_composite_base_font(raw_core)

            build_mono_autohint(
                raw_core, raw_core, ordinary_hinted_core, make_font_config()
            )
            self._build_composite_hinted_font(raw_core, composite_hinted_core)

            # Verify the composite-hinted base fixture actually contains ttfautohint
            # composite bookkeeping (.ttfautohint + composite glyph program).
            with load_font(composite_hinted_core) as comp_font:
                self.assertIn(".ttfautohint", comp_font.getGlyphOrder())
                comp_glyf = comp_font.table("glyf")
                self.assertTrue(comp_glyf["Aacute"].program.getBytecode())
                self.assertTrue(comp_glyf[".ttfautohint"].program.getBytecode())

            with build_test_font(
                cjk_path, glyph_order=[".notdef", "cjk"], cjk_width=950
            ):
                pass

            flags = (
                freetype.FT_LOAD_FLAGS["FT_LOAD_DEFAULT"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_NO_BITMAP"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_NO_AUTOHINT"]
                | freetype.FT_LOAD_FLAGS["FT_LOAD_PEDANTIC"]
            )
            core_paths = {
                "raw": raw_core,
                "ordinary": ordinary_hinted_core,
                "composite": composite_hinted_core,
            }
            # (base_kind, final_hint_params | None, scale_factor, expected_error_regex)
            cases: list[
                tuple[str, dict[str, object] | None, tuple[float, float], str | None]
            ] = [
                ("raw", None, (1.0, 1.0), None),
                ("ordinary", None, (1.0, 1.0), None),
                ("raw", {}, (1.0, 1.0), None),
                ("ordinary", {}, (1.0, 1.0), None),
                ("raw", {"hint_composites": True}, (0.8, 0.8), None),
                ("composite", None, (1.0, 1.0), None),
                (
                    "composite",
                    None,
                    (0.8, 0.8),
                    r"Cannot apply non-identity geometry transforms.*\.ttfautohint",
                ),
                (
                    "composite",
                    {},
                    (1.0, 1.0),
                    r"Cannot re-hint a font.*\.ttfautohint",
                ),
                (
                    "composite",
                    {"hint_composites": True},
                    (1.0, 1.0),
                    r"Cannot re-hint a font.*\.ttfautohint",
                ),
            ]
            for idx, (
                base_kind,
                final_params,
                scale_factor,
                expected_error,
            ) in enumerate(cases):
                with self.subTest(
                    base_kind=base_kind,
                    final_params=final_params,
                    scale_factor=scale_factor,
                ):
                    case_dir = root / f"case_{idx}"
                    case_dir.mkdir()
                    config = make_font_config()
                    config.feature.hinted = base_kind != "raw"
                    config.behavior.apply_fea_file = True
                    runtime_context = make_runtime_context(case_dir)
                    runtime_context.src_dir = str(case_dir)
                    feature_path = Path(runtime_context.feature_file_path(False, True))
                    feature_path.parent.mkdir(parents=True, exist_ok=True)
                    feature_path.write_text(
                        "languagesystem DFLT dflt;\n", encoding="utf-8"
                    )
                    entry = make_custom_entry("CN")
                    entry.common_options.scale_factor = scale_factor
                    job = CJKStaticMergeJob(
                        entry=entry,
                        style_compact="Regular",
                        core_path=str(core_paths[base_kind]),
                        cjk_base_path=str(cjk_path),
                        output_dir=str(case_dir),
                        font_config=config,
                        runtime_context=runtime_context,
                        locale_suffix="NF-CN",
                    )
                    out_path = case_dir / "MapleMono-NF-CN-Regular.ttf"

                    if expected_error is not None:
                        with self.assertRaisesRegex(ValueError, expected_error):
                            merge_cached_cjk_static_font_job(job)
                            if final_params is not None:
                                autohint_static_fonts(out_path, final_params)
                        continue

                    merge_cached_cjk_static_font_job(job)
                    if final_params is not None:
                        autohint_static_fonts(out_path, final_params)

                    with load_font(out_path) as out_font:
                        cmap = out_font.getBestCmap() or {}
                        glyf = out_font.table("glyf")
                        if base_kind != "raw" or final_params is not None:
                            self.assertTrue(glyf[cmap[ord("o")]].program.getBytecode())
                        else:
                            self.assertFalse(glyf[cmap[ord("o")]].program.getBytecode())
                        if base_kind == "composite" or (
                            final_params and final_params.get("hint_composites")
                        ):
                            self.assertTrue(
                                has_ttfautohint_composite_bookkeeping(out_font)
                            )
                            self.assertTrue(glyf[cmap[0x00C1]].program.getBytecode())

                    face = freetype.Face(str(out_path))
                    face.set_pixel_sizes(12, 12)
                    for cp in (ord("o"), ord("A"), 0x0301, 0x00C1, 0x4E00):
                        face.load_char(chr(cp), flags)

    def test_post3_composite_hinted_preflight_rejects_without_mutating_font(
        self,
    ) -> None:
        from scripts.font_ops.glyph_transform import change_glyph_width_or_scale
        from scripts.font_ops.hinting import (
            autohint_static_fonts,
            has_ttfautohint_composite_bookkeeping,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_path = root / "raw.ttf"
            hinted_path = root / "hinted.ttf"
            post3_path = root / "post3.ttf"

            self._build_composite_base_font(
                raw_path, family_name="Post3", include_fullwidth_composite=True
            )
            self._build_composite_hinted_font(raw_path, hinted_path)

            with load_font(hinted_path) as hinted_font:
                self.assertIn(".ttfautohint", hinted_font.getGlyphOrder())
                post_table: Any = hinted_font["post"]
                post_table.formatType = 3.0
                hinted_font.save(post3_path)

            with load_font(post3_path) as post3_font:
                self.assertNotIn(".ttfautohint", post3_font.getGlyphOrder())
                self.assertTrue(has_ttfautohint_composite_bookkeeping(post3_font))

                before = self._snapshot_font_geometry(post3_font)

                with self.assertRaisesRegex(
                    ValueError,
                    r"Cannot apply non-identity geometry transforms.*\.ttfautohint",
                ):
                    change_glyph_width_or_scale(
                        post3_font,
                        match_width=1200,
                        target_width=1000,
                        scale_factor=(0.8, 0.8),
                    )

                # Preflight must reject before decomposition or any outline/metric mutation.
                self.assertEqual(self._snapshot_font_geometry(post3_font), before)
                self.assertTrue(has_ttfautohint_composite_bookkeeping(post3_font))

            with self.assertRaisesRegex(
                ValueError, r"Cannot re-hint a font.*\.ttfautohint"
            ):
                autohint_static_fonts(post3_path, {})

    def test_special_quote_translation_preflight_on_composite_hinted_font(
        self,
    ) -> None:
        from scripts.font_ops.glyph_transform import change_glyph_width_or_scale
        from scripts.font_ops.hinting import has_ttfautohint_composite_bookkeeping

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_path = root / "raw.ttf"
            hinted_path = root / "hinted.ttf"

            self._build_composite_base_font(
                raw_path, family_name="Quote", include_fullwidth_quote=True
            )
            self._build_composite_hinted_font(raw_path, hinted_path)

            with load_font(hinted_path) as font:
                self.assertTrue(has_ttfautohint_composite_bookkeeping(font))
                before = self._snapshot_font_geometry(font)

                # Genuinely identity transforms remain allowed without mutating the font.
                change_glyph_width_or_scale(
                    font,
                    match_width=1200,
                    target_width=1200,
                    scale_factor=(1.0, 1.0),
                    special_names=["o"],
                )
                change_glyph_width_or_scale(
                    font,
                    match_width=1000,
                    target_width=1000,
                    scale_factor=(1.0, 1.0),
                    special_names=["quotedblleft"],
                )
                self.assertEqual(self._snapshot_font_geometry(font), before)

                # Matching special left/right quote translation must be rejected once in preflight.
                with (
                    patch(
                        "scripts.font_ops.hinting.has_ttfautohint_composite_bookkeeping",
                        wraps=has_ttfautohint_composite_bookkeeping,
                    ) as mock_detect,
                    self.assertRaisesRegex(
                        ValueError,
                        r"Cannot apply non-identity geometry transforms.*\.ttfautohint",
                    ),
                ):
                    change_glyph_width_or_scale(
                        font,
                        match_width=1200,
                        target_width=1200,
                        scale_factor=(1.0, 1.0),
                        special_names=["quotedblleft"],
                    )

                self.assertEqual(mock_detect.call_count, 1)
                self.assertEqual(self._snapshot_font_geometry(font), before)

    def test_vf_hinting_cache_is_local_to_enabled_cjk_outputs(self) -> None:
        from scripts.pipeline.cache import StageCacheTracker
        from scripts.pipeline.orchestrator import BuildPlan

        with tempfile.TemporaryDirectory() as tmp:
            plan = BuildPlan(
                target_styles=None,
                required_base_formats=("variable",),
                build_woff2=False,
                build_nerd_font=False,
                build_nerd_font_variable=False,
                cjk_mode="variable",
                cleanup_base_static=False,
                archive=False,
            )
            tracker = StageCacheTracker(
                make_font_config(), make_runtime_context(Path(tmp)), plan
            )
            entry = make_custom_entry("CN")
            targets = [("cn", entry, "CN")]
            base = tracker.stage_cache_identity("variable")
            disabled = tracker.stage_cache_identity("cn", targets)
            entry.common_options.variable_autohint = True
            enabled = tracker.stage_cache_identity("cn", targets)
            self.assertNotEqual(enabled, disabled)
            with patch("scripts.pipeline.cache.VARIABLE_HINTING_REVISION", 999):
                self.assertEqual(tracker.stage_cache_identity("variable"), base)
                self.assertNotEqual(
                    tracker.stage_cache_identity("cn", targets), enabled
                )
                entry.common_options.variable_autohint = False
                self.assertEqual(tracker.stage_cache_identity("cn", targets), disabled)

    def test_hinting_cache_invalidation_is_stage_local(self) -> None:
        from scripts.pipeline.cache import StageCacheTracker, stage_identity
        from scripts.pipeline.orchestrator import BuildPlan

        def make_tracker(root: Path, *, use_hinted: bool):
            config = make_font_config()
            config.feature.hinted = use_hinted
            entry = make_custom_entry("CN")
            plan = BuildPlan(
                target_styles=None,
                required_base_formats=("variable", "ttf"),
                build_woff2=True,
                build_nerd_font=True,
                build_nerd_font_variable=False,
                cjk_mode="static",
                cleanup_base_static=False,
                archive=False,
            )
            tracker = StageCacheTracker(config, make_runtime_context(root), plan)
            targets = [("cn", entry, "CN"), ("nf-cn", entry, "NF-CN")]
            return config, tracker, targets

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                StageCacheTracker, "current_build_identity", return_value="base-id"
            ),
        ):
            root = Path(tmp)
            config, hinted_tracker, hinted_targets = make_tracker(root, use_hinted=True)
            _, unhinted_tracker, unhinted_targets = make_tracker(root, use_hinted=False)

            ttf_key = hinted_tracker.stage_cache_identity("ttf")
            new_autohint_key = hinted_tracker.stage_cache_identity("ttf-autohint")
            # Pre-PR ttf-autohint identity: same config and ttf dependency, without fallback_scaling_default.
            old_autohint_key = stage_identity(
                {
                    "ttfautohint_param": config.ttfautohint_param,
                    "use_hinted": config.use_hinted,
                },
                "ttf-autohint",
                {"ttf": ttf_key},
            )
            self.assertNotEqual(new_autohint_key, old_autohint_key)

            # Compare dependent stages against the previous ttf-autohint identity
            # with the exact same config and upstream base stages.
            orig_stage_id = StageCacheTracker.stage_cache_identity

            def with_old_autohint(
                tracker_self: StageCacheTracker,
                stage: str,
                cjk_targets=None,
            ) -> str:
                if stage == "ttf-autohint":
                    return old_autohint_key
                return orig_stage_id(tracker_self, stage, cjk_targets)

            new_ids = {
                stage: hinted_tracker.stage_cache_identity(stage, hinted_targets)
                for stage in ("variable", "ttf", "woff2", "nf", "cn", "nf-cn")
            }
            unhinted_new_ids = {
                stage: unhinted_tracker.stage_cache_identity(stage, unhinted_targets)
                for stage in ("nf", "cn", "nf-cn")
            }
            with patch.object(
                StageCacheTracker,
                "stage_cache_identity",
                autospec=True,
                side_effect=with_old_autohint,
            ):
                old_ids = {
                    stage: hinted_tracker.stage_cache_identity(stage, hinted_targets)
                    for stage in ("variable", "ttf", "woff2", "nf", "cn", "nf-cn")
                }
                unhinted_old_ids = {
                    stage: unhinted_tracker.stage_cache_identity(
                        stage, unhinted_targets
                    )
                    for stage in ("nf", "cn", "nf-cn")
                }

            for base_stage in ("variable", "ttf", "woff2"):
                self.assertEqual(new_ids[base_stage], old_ids[base_stage], base_stage)
            for hinted_stage in ("nf", "cn", "nf-cn"):
                self.assertNotEqual(
                    new_ids[hinted_stage], old_ids[hinted_stage], hinted_stage
                )
            for unhinted_stage in ("nf", "cn", "nf-cn"):
                self.assertEqual(
                    unhinted_new_ids[unhinted_stage],
                    unhinted_old_ids[unhinted_stage],
                    unhinted_stage,
                )


if __name__ == "__main__":
    unittest.main()
