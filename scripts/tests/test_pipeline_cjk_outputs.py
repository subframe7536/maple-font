from __future__ import annotations

import json
import plistlib
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib.tables.ttProgram import Program

from scripts.font_ops.fonttools import TTFont, load_font, newTable
from scripts.pipeline.cjk.static import (
    CJKStaticMergeJob,
    cjk_static_base_profiles,
    merge_cached_cjk_static_font_job,
)
from scripts.pipeline.cjk.variable import _filter_cn_fea_for_glyphs, _merge_gsub_table
from scripts.pipeline.orchestrator import MapleBuildPipeline
from scripts.pipeline.plan import BuildPlan
from scripts.pipeline.session import ExecutionPlan
from scripts.pipeline.stages.cjk import build_cjk_stage
from scripts.tests.cjk_font_fixtures import build_test_font
from scripts.tests.pipeline_fixtures import (
    make_custom_entry,
    make_font_config,
    make_runtime_context,
    write_test_font,
)
from scripts.utils.process import SynchronousExecutor


class PipelineCJKOutputsTest(unittest.TestCase):
    def test_cn_filter_keeps_supported_rules(self) -> None:
        result = _filter_cn_fea_for_glyphs(
            "feature liga {sub A B by C;} liga; feature cv95 {sub A by B; sub missing by C; sub A by missing;} cv95;",
            {"A", "B", "C"},
        )
        self.assertIn("sub A B by C;", result)
        self.assertIn("sub A by B;", result)
        self.assertNotIn("missing", result)

    def test_chinese_language_inherits_defaults_and_isolates_locl(self) -> None:
        with TTFont() as base, TTFont() as extra:
            for font in (base, extra):
                font.setGlyphOrder([".notdef", "A", "B", "C", "D"])
            addOpenTypeFeaturesFromString(
                base,
                "languagesystem DFLT dflt; languagesystem latn dflt; languagesystem latn AZE; feature calt {sub A by B;} calt; feature ccmp {sub B by C;} ccmp; feature locl {script latn;language AZE; sub A by C;} locl;",
            )
            addOpenTypeFeaturesFromString(
                extra,
                "feature ccmp {sub C by D;} ccmp; feature locl {language ZHT;sub A by D;} locl;",
            )
            _merge_gsub_table(base, extra)
            gsub = base["GSUB"].table
            scripts = {s.ScriptTag: s.Script for s in gsub.ScriptList.ScriptRecord}
            records = gsub.FeatureList.FeatureRecord
            for tag in ("DFLT", "hani", "latn"):
                script = scripts[tag]
                langs = {
                    lang.LangSysTag.strip(): lang.LangSys.FeatureIndex
                    for lang in script.LangSysRecord
                }
                self.assertEqual(
                    [records[i].FeatureTag for i in langs["ZHT"]],
                    ["calt", "ccmp", "locl"],
                )
                self.assertEqual(
                    [records[i].FeatureTag for i in script.DefaultLangSys.FeatureIndex],
                    ["calt", "ccmp"],
                )
                if tag == "latn":
                    self.assertNotEqual(langs["ZHT"], langs["AZE"])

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
                    "scripts.pipeline.cjk.static.merge_ttfonts", return_value=font
                ) as merge,
                patch(
                    "scripts.pipeline.cjk.static.postprocess_cjk_extended_static_font",
                    return_value="MapleMono-JP-Regular",
                ),
                patch("scripts.pipeline.cjk.static.save_font_atomic"),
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
            lib = root / "MapleMono-Regular.ufo" / "lib.plist"
            lib.parent.mkdir()
            lib.write_bytes(
                plistlib.dumps(
                    {"public.postscriptNames": {"box-dev": "box", "cjk-dev": "cjk"}}
                )
            )
            feature_path.write_text(
                "feature liga { sub box-dev by cjk; } liga;\n", encoding="utf-8"
            )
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
                lookup = output["GSUB"].table.LookupList.Lookup[0]
                self.assertEqual(lookup.SubTable[0].mapping, {cmap[0x41]: cmap[0x4E00]})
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
            pipeline.cache._cache_record = {
                "stages": {
                    "jp-static": {"key": "old-jp"},
                    "cn-static": {"key": "keep-cn"},
                },
            }
            pipeline.cache.invalidate_recorded_stage("jp-static")

            record = json.loads((root / "build-cache.json").read_text())
            self.assertEqual(record["stages"], {"cn-static": {"key": "keep-cn"}})

    def test_cjk_stage_paths_only_include_target_styles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font_config = make_font_config()
            font_config.behavior.debug = True
            font_config.cjk.entries = [make_custom_entry("JP")]
            runtime_context = make_runtime_context(Path(tmp))
            output_dir = Path(runtime_context.output_dir) / "JP"
            write_test_font(output_dir / "MapleMono-JP-Regular.ttf")
            write_test_font(output_dir / "MapleMono-JP-Italic.ttf")
            write_test_font(output_dir / "MapleMono-JP-Bold.ttf")

            pipeline = MapleBuildPipeline(font_config, runtime_context)
            self.assertEqual(
                {path.name for path in pipeline.session.existing_cjk_paths("JP")},
                {"MapleMono-JP-Regular.ttf", "MapleMono-JP-Italic.ttf"},
            )

            note = output_dir / "notes.txt"
            note.write_text("keep")
            execution = ExecutionPlan((), False, runtime_context, frozenset())
            with patch(
                "scripts.pipeline.stages.cjk.build_cjk_extended_static_fonts_from_cache",
                return_value=0,
            ):
                build_cjk_stage(pipeline.session, execution, SynchronousExecutor())
            self.assertFalse((output_dir / "MapleMono-JP-Bold.ttf").exists())
            self.assertTrue(note.is_file())

    def test_cjk_variable_stage_paths_only_include_current_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font_config = make_font_config()
            font_config.behavior.cjk_output_format = "variable"
            font_config.cjk.entries = [make_custom_entry("JP")]
            runtime_context = make_runtime_context(Path(tmp))
            output_dir = Path(runtime_context.output_dir) / "Variable-JP"
            write_test_font(output_dir / "MapleMono-JP[wght].ttf")
            write_test_font(output_dir / "MapleMono-JP-Italic[wght].ttf")
            write_test_font(output_dir / "MapleMono-OLD[wght].ttf")

            pipeline = MapleBuildPipeline(font_config, runtime_context)
            self.assertEqual(
                {path.name for path in pipeline.session.existing_cjk_paths("JP")},
                {"MapleMono-JP[wght].ttf", "MapleMono-JP-Italic[wght].ttf"},
            )

    def test_cjk_cache_stages_split_locale_and_nf_profiles(self) -> None:
        runtime_context = make_runtime_context(Path("/tmp/maple-font-stage-test"))
        font_config = make_font_config()
        font_config.nerd_font.enable = True
        font_config.behavior.use_cjk_both = True
        font_config.cjk.entries = [make_custom_entry("HK"), make_custom_entry("JP")]
        runtime_context.is_nf_built = True
        pipeline = MapleBuildPipeline(font_config, runtime_context)

        self.assertEqual(
            list(pipeline.plan.cjk_targets),
            [
                "nf-hk-static",
                "hk-static",
                "nf-jp-static",
                "jp-static",
            ],
        )
        self.assertNotEqual(
            pipeline.cache.stage_cache_identity("hk-static"),
            pipeline.cache.stage_cache_identity("jp-static"),
        )

    def test_cjk_cache_record_uses_the_upstream_stage_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            font_config = make_font_config()
            font_config.nerd_font.enable = False
            font_config.behavior.cache = True
            font_config.behavior.debug = True
            font_config.cjk.entries = [make_custom_entry("JP")]
            runtime_context = make_runtime_context(Path(tmp))
            pipeline = MapleBuildPipeline(font_config, runtime_context)
            paths = pipeline.session.cjk_paths("JP")
            for path in paths:
                write_test_font(path)

            pipeline.cache.mark_stage_rebuilt("jp-static", paths)
            pipeline.write_cache_record()

            record = json.loads(
                (Path(runtime_context.output_dir) / "build-cache.json").read_text()
            )
            self.assertEqual(
                record["stages"]["jp-static"]["key"],
                pipeline.cache.stage_cache_identity("jp-static"),
            )

    def test_static_cjk_profiles_use_nfpropo_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime_context = make_runtime_context(Path(tmp))
            font_config = make_font_config()
            font_config.nerd_font.enable = True
            font_config.nerd_font.propo = True
            font_config.cjk.entries = [make_custom_entry("HK")]
            targets = list(BuildPlan.from_config(font_config).cjk_targets.values())

            profiles = cjk_static_base_profiles(font_config, runtime_context, targets)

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
        from scripts.pipeline.derived import build_mono_autohint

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
        from scripts.pipeline.derived import build_mono_autohint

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
        from scripts.font_ops.hinting import (
            autohint_static_fonts,
            has_ttfautohint_composite_bookkeeping,
        )
        from scripts.font_ops.transform import change_glyph_width_or_scale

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
        from scripts.font_ops.hinting import has_ttfautohint_composite_bookkeeping
        from scripts.font_ops.transform import change_glyph_width_or_scale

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

    def test_hinting_cache_invalidation_is_stage_local(self) -> None:
        from scripts.pipeline.cache import StageCacheTracker, stage_identity
        from scripts.pipeline.plan import BuildPlan

        def make_tracker(root: Path, *, use_hinted: bool):
            config = make_font_config()
            config.feature.hinted = use_hinted
            config.nerd_font.enable = True
            config.behavior.use_cjk_both = True
            config.cjk.entries = [make_custom_entry("CN")]
            plan = BuildPlan.from_config(config)
            tracker = StageCacheTracker(config, make_runtime_context(root), plan)
            return config, tracker

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                StageCacheTracker, "current_build_identity", return_value="base-id"
            ),
        ):
            root = Path(tmp)
            config, hinted_tracker = make_tracker(root, use_hinted=True)
            _, unhinted_tracker = make_tracker(root, use_hinted=False)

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
            ) -> dict[str, Any]:
                if stage == "ttf-autohint":
                    return old_autohint_key
                return orig_stage_id(tracker_self, stage)

            upstream = ("variable", "ttf", "woff2")
            downstream = ("nf", "cn-static", "nf-cn-static")
            new_ids = {
                stage: hinted_tracker.stage_cache_identity(stage)
                for stage in upstream + downstream
            }
            unhinted_new_ids = {
                stage: unhinted_tracker.stage_cache_identity(stage)
                for stage in downstream
            }
            with patch.object(
                StageCacheTracker,
                "stage_cache_identity",
                autospec=True,
                side_effect=with_old_autohint,
            ):
                old_ids = {
                    stage: hinted_tracker.stage_cache_identity(stage)
                    for stage in upstream + downstream
                }
                unhinted_old_ids = {
                    stage: unhinted_tracker.stage_cache_identity(stage)
                    for stage in downstream
                }

            for base_stage in upstream:
                self.assertEqual(new_ids[base_stage], old_ids[base_stage], base_stage)
            for hinted_stage in downstream:
                self.assertNotEqual(
                    new_ids[hinted_stage], old_ids[hinted_stage], hinted_stage
                )
            for unhinted_stage in downstream:
                self.assertEqual(
                    unhinted_new_ids[unhinted_stage],
                    unhinted_old_ids[unhinted_stage],
                    unhinted_stage,
                )


if __name__ == "__main__":
    unittest.main()
