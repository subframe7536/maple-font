from __future__ import annotations

import plistlib
import tempfile
import unittest
from pathlib import Path
from typing import cast

from fontTools.ttLib import newTable
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from scripts.cjk.italic import skew_glyphs
from scripts.font_ops.fonttools import instantiate_variable_font
from scripts.font_ops.transform import reduce_glyph_side_bearings
from scripts.font_ops.variable import (
    _interpolated_coordinates,
    get_unicode_cmap,
    merge_masters_into_vf,
    merge_vf,
    rebuild_weight_masters_with_regular_default,
    variation_scalar,
)
from scripts.tests.cjk_font_fixtures import (
    CMAP,
    GLYPH_ORDER,
    build_test_font,
    glyph_coordinates,
    roundtrip_font,
)


class CJKVariableOperationsTest(unittest.TestCase):
    def test_shared_component_keeps_source_variations(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            build_test_font(
                Path(tmp) / "base.ttf",
                glyph_order=[".notdef", "box"],
                box_width=250,
                variable=True,
            ) as base,
            build_test_font(Path(tmp) / "extra.ttf", variable=True) as extra,
        ):
            merge_vf(base, extra)
            for weight, width in ((100, 260), (400, 300), (900, 360)):
                with instantiate_variable_font(
                    base, {"wght": weight}, static=True
                ) as instance:
                    xs = [x for x, _ in glyph_coordinates(instance, "box.component")]
                    self.assertEqual(max(xs) - min(xs), width)

    def test_sparse_deltas_keep_phantom_points(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            build_test_font(Path(tmp) / "vf.ttf", variable=True) as font,
        ):
            font["gvar"].variations["box"] = [
                TupleVariation(
                    {"wght": (0.0, 1.0, 1.0)},
                    [(15, 0), None, None, None, None, (5, 0), None, None],
                )
            ]
            original = _interpolated_coordinates(font, "box", "wght", 0.0)
            actual = _interpolated_coordinates(font, "box", "wght", 1.0)
            self.assertEqual(
                [
                    cast("tuple[float,float]", actual[i])[0]
                    - cast("tuple[float,float]", original[i])[0]
                    for i in range(8)
                ],
                [15, 15, 15, 15, 0, 5, 0, 0],
            )

    def test_variation_scalar_follows_normalized_support_region(self) -> None:
        support = (-1.0, 0.5, 1.0)

        self.assertEqual(variation_scalar(support, -1.1), 0.0)
        self.assertEqual(variation_scalar(support, -0.25), 0.5)
        self.assertEqual(variation_scalar(support, 0.5), 1.0)
        self.assertEqual(variation_scalar(support, 0.75), 0.5)
        self.assertEqual(variation_scalar(support, 1.1), 0.0)

    def test_reduce_side_bearings_preserves_variable_glyph_shapes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font = build_test_font(root / "variable.ttf", variable=True)
            font["hmtx"].metrics.update(
                {
                    "box": (600, 50),
                    "box.component": (600, 90),
                    "cjk": (1200, 80),
                }
            )
            original_coordinates = {
                glyph_name: glyph_coordinates(font, glyph_name)
                for glyph_name in ("box", "box.component", "cjk")
            }
            original_variations = {
                glyph_name: [
                    list(variation.coordinates or ())
                    for variation in font["gvar"].variations[glyph_name]
                ]
                for glyph_name in ("box", "box.component", "cjk")
            }

            reduce_glyph_side_bearings(
                font,
                ("box", "box.component", "cjk"),
                {600: 550, 1200: 1100},
            )
            adjusted = roundtrip_font(font, root / "adjusted.ttf")
            self.addCleanup(adjusted.close)

            self.assertEqual(adjusted["hmtx"].metrics["box"], (550, 25))
            self.assertEqual(adjusted["hmtx"].metrics["box.component"], (550, 65))
            self.assertEqual(adjusted["hmtx"].metrics["cjk"], (1100, 30))
            for glyph_name, shift_x in (
                ("box", -25),
                ("box.component", -25),
                ("cjk", -50),
            ):
                self.assertEqual(
                    glyph_coordinates(adjusted, glyph_name),
                    [(x + shift_x, y) for x, y in original_coordinates[glyph_name]],
                )
                self.assertEqual(
                    [
                        list(variation.coordinates or ())
                        for variation in adjusted["gvar"].variations[glyph_name]
                    ],
                    original_variations[glyph_name],
                )

    def test_supplementary_ideographs_survive_both_variable_merges(self) -> None:
        extension_b = 0x20021
        compat_supplement = 0x2F800
        feature_cmap = {0x41: "box"}
        core_cmap = {0x41: "box.component", 0xE000: "box"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (
                build_test_font(
                    root / "feature.ttf",
                    glyph_order=GLYPH_ORDER[:3],
                    cmap=feature_cmap,
                    variable=True,
                ) as feature,
                build_test_font(
                    root / "source-master.ttf",
                    cmap={extension_b: "cjk", compat_supplement: "cjk"},
                ) as master,
                build_test_font(
                    root / "core.ttf",
                    glyph_order=GLYPH_ORDER[:3],
                    cmap=core_cmap,
                    variable=True,
                ) as core,
            ):
                self.assertTrue(
                    all(table.format != 12 for table in feature["cmap"].tables)
                )
                mappings = {extension_b: "cjk", compat_supplement: "cjk"}

                added, count = merge_masters_into_vf(feature, master, master, master)
                self.assertEqual((added, count), (["cjk"], len(mappings)))
                with roundtrip_font(feature, root / "cn-base.ttf") as cn_base:
                    self.assertEqual(cn_base.getBestCmap(), feature_cmap | mappings)
                    merged, _, count = merge_vf(core, cn_base)
                    self.assertEqual(count, len(mappings))
                    with roundtrip_font(merged, root / "final.ttf") as final:
                        self.assertEqual(final.getBestCmap(), core_cmap | mappings)
                        for table in final["cmap"].tables:
                            if table.format == 4:
                                self.assertEqual(table.cmap, core_cmap)
                            if table.format == 12:
                                self.assertEqual(table.cmap, core_cmap | mappings)

    def test_merge_preserves_font_data_and_invalidates_metric_variations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = build_test_font(
                root / "base.ttf",
                glyph_order=GLYPH_ORDER[:3],
                variable=True,
            )
            extra = build_test_font(
                root / "extra.ttf",
                cjk_width=460,
                variable=True,
            )
            self.addCleanup(extra.close)
            expected_metric = extra["hmtx"].metrics["cjk"]
            expected_base_metric = base["hmtx"].metrics["box"]
            expected_variations = [
                (variation.axes, list(variation.coordinates or ()))
                for variation in extra["gvar"].variations["cjk"]
            ]
            base["HVAR"] = newTable("HVAR")
            base["VVAR"] = newTable("VVAR")

            merged, added_glyphs, added_codepoints = merge_vf(base, extra)
            reopened = roundtrip_font(merged, root / "merged.ttf")
            self.addCleanup(reopened.close)

            self.assertEqual(added_glyphs, ["cjk"])
            self.assertEqual(added_codepoints, 1)
            self.assertEqual(reopened.getGlyphOrder(), GLYPH_ORDER)
            self.assertEqual(get_unicode_cmap(reopened), CMAP)
            self.assertEqual(reopened["hmtx"].metrics["cjk"], expected_metric)
            self.assertEqual(reopened["hmtx"].metrics["box"], expected_base_metric)
            axis = reopened["fvar"].axes[0]
            self.assertEqual(
                (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue),
                ("wght", 100, 400, 900),
            )
            self.assertEqual(
                [
                    (variation.axes, list(variation.coordinates or ()))
                    for variation in reopened["gvar"].variations["cjk"]
                ],
                expected_variations,
            )
            self.assertNotIn("HVAR", reopened)
            self.assertNotIn("VVAR", reopened)

    def test_rebuild_weight_masters_roundtrips_min_default_and_max(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            variable = build_test_font(
                root / "variable.ttf",
                box_width=280,
                cjk_width=380,
                variable=True,
            )
            masters = [
                build_test_font(
                    root / f"master-{weight}.ttf",
                    box_width=box_width,
                    cjk_width=cjk_width,
                )
                for weight, box_width, cjk_width in (
                    (100, 240, 340),
                    (400, 320, 420),
                    (900, 420, 540),
                )
            ]
            variable["HVAR"] = newTable("HVAR")
            variable["MVAR"] = newTable("MVAR")
            variable["avar"] = newTable("avar")
            variable["avar"].segments = {
                "wght": {-1.0: -1.0, 0.0: 0.0, 0.5: 0.375, 1.0: 1.0}
            }

            min_master, regular_master, max_master = masters
            rebuild_weight_masters_with_regular_default(
                variable, min_master, regular_master, max_master
            )
            rebuilt = roundtrip_font(variable, root / "rebuilt.ttf")
            self.addCleanup(rebuilt.close)

            self.assertNotIn("HVAR", rebuilt)
            self.assertNotIn("MVAR", rebuilt)
            self.assertEqual(rebuilt["avar"].segments, variable["avar"].segments)
            for weight, master in zip((100, 400, 900), masters, strict=False):
                instance = instantiate_variable_font(
                    rebuilt, {"wght": weight}, static=True
                )
                reopened = roundtrip_font(instance, root / f"instance-{weight}.ttf")
                try:
                    self.assertEqual(reopened.getGlyphOrder(), master.getGlyphOrder())
                    for glyph_name in GLYPH_ORDER:
                        self.assertEqual(
                            glyph_coordinates(reopened, glyph_name),
                            glyph_coordinates(master, glyph_name),
                        )
                        self.assertEqual(
                            reopened["hmtx"].metrics[glyph_name],
                            master["hmtx"].metrics[glyph_name],
                        )
                finally:
                    reopened.close()
                    master.close()

    def test_skew_preserves_advances_and_recomputes_simple_and_composite_lsbs(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font = build_test_font(root / "upright.ttf")
            original_advances = {
                glyph_name: font["hmtx"].metrics[glyph_name][0]
                for glyph_name in ("box", "box.component")
            }
            original_coordinates = glyph_coordinates(font, "box")

            skew_glyphs(font, 12)
            skewed = roundtrip_font(font, root / "skewed.ttf")
            self.addCleanup(skewed.close)

            self.assertNotEqual(glyph_coordinates(skewed, "box"), original_coordinates)
            for glyph_name in ("box", "box.component"):
                glyph = skewed["glyf"][glyph_name]
                glyph.recalcBounds(skewed["glyf"])
                advance, lsb = skewed["hmtx"].metrics[glyph_name]
                self.assertEqual(advance, original_advances[glyph_name])
                self.assertEqual(lsb, glyph.xMin)
                self.assertLess(glyph.xMin, glyph.xMax)
                self.assertLess(glyph.yMin, glyph.yMax)


class CJKVariableFeatureShapingTest(unittest.TestCase):
    @staticmethod
    def _build_punctuation_vf(path: Path) -> Path:
        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen

        glyph_order = [".notdef", "A", "A.alt", "uni3002", "uni3002.tw"]
        fb = FontBuilder(1000, isTTF=True)
        fb.setupGlyphOrder(glyph_order)
        fb.setupCharacterMap({0x0041: "A", 0x3002: "uni3002"})

        def rect_glyph(x0: int, y0: int, x1: int, y1: int):
            pen = TTGlyphPen(None)
            pen.moveTo((x0, y0))
            pen.lineTo((x1, y0))
            pen.lineTo((x1, y1))
            pen.lineTo((x0, y1))
            pen.closePath()
            return pen.glyph()

        fb.setupGlyf(
            {
                ".notdef": rect_glyph(0, 0, 500, 700),
                "A": rect_glyph(50, 0, 550, 700),
                "A.alt": rect_glyph(80, 0, 520, 700),
                "uni3002": rect_glyph(100, 100, 300, 300),
                "uni3002.tw": rect_glyph(400, 400, 600, 600),
            }
        )
        fb.setupHorizontalMetrics(
            {
                ".notdef": (600, 0),
                "A": (600, 50),
                "A.alt": (600, 80),
                "uni3002": (1000, 100),
                "uni3002.tw": (1000, 400),
            }
        )
        fb.setupHorizontalHeader(ascent=800, descent=-200)
        fb.setupNameTable({"familyName": "MapleTest", "styleName": "Regular"})
        fb.setupOS2()
        fb.setupPost()
        fb.setupFvar(
            [("wght", 100, 400, 900, "Weight")],
            [],
        )
        fb.setupGvar(
            {
                ".notdef": [],
                "A": [],
                "A.alt": [],
                "uni3002": [
                    TupleVariation(
                        {"wght": (0.0, 1.0, 1.0)},
                        [(10, 0), (10, 0), (10, 0), (10, 0), None, None, None, None],
                    )
                ],
                "uni3002.tw": [
                    TupleVariation(
                        {"wght": (0.0, 1.0, 1.0)},
                        [
                            (40, 20),
                            (40, 20),
                            (40, 20),
                            (40, 20),
                            None,
                            None,
                            None,
                            None,
                        ],
                    )
                ],
            }
        )
        font = fb.font
        addOpenTypeFeaturesFromString(
            font,
            "feature calt { sub A by A.alt; } calt;\n",
        )
        font.save(path)
        font.close()
        return path

    @staticmethod
    def _shape_glyph_names(
        font_path: Path,
        text: str,
        *,
        features: dict[str, bool] | None = None,
        language: str | None = None,
    ) -> list[str]:
        import uharfbuzz as hb

        from scripts.font_ops.fonttools import TTFont

        blob = hb.Blob.from_file_path(str(font_path))
        face = hb.Face(blob)
        hb_font = hb.Font(face)
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        if language is not None:
            buf.language = language
        hb.shape(hb_font, buf, features or {})
        with TTFont(font_path) as tt:
            glyph_order = tt.getGlyphOrder()
        return [glyph_order[info.codepoint] for info in buf.glyph_infos]

    def _apply_mode(
        self,
        root: Path,
        *,
        cv99_mode: str,
        freeze_feature: str | None = None,
        use_fea_file: bool = False,
        is_italic: bool = False,
    ) -> Path:
        from scripts.cjk.config import CJKBuildConfig, CJKOutputConfig, CJKSourceConfig
        from scripts.config.base import (
            CJKCommonBuildOptions,
            ResolvedCJKBuildEntry,
            ResolvedConfig,
        )
        from scripts.feature.compiler import generate_fea_string_cn_only
        from scripts.font_ops.fonttools import TTFont
        from scripts.pipeline.cjk.variable import (
            CJKVariableMergeJob,
            _apply_cjk_variable_features,
            _merge_cjk_variable_font_job,
        )
        from scripts.tests.pipeline_fixtures import make_runtime_context

        # Ensure generated CN-only feature matches the checked-in sources/features/cn.fea
        root.mkdir(parents=True, exist_ok=True)
        cn_fea = Path("sources/features/cn.fea").read_text(encoding="utf-8")
        expected_body = cn_fea.removeprefix(
            "# Auto generated by `python task.py fea`\n\n"
        )
        self.assertEqual(generate_fea_string_cn_only().strip(), expected_body.strip())

        font_path = self._build_punctuation_vf(root / f"vf-{cv99_mode}.ttf")
        out_path = root / f"vf-{cv99_mode}-out.ttf"
        config = ResolvedConfig()
        config.feature_freeze["cv99"] = cv99_mode
        config.behavior.apply_fea_file = use_fea_file
        entry = ResolvedCJKBuildEntry(
            entry_id="cn",
            locale_name="CN",
            build_config=CJKBuildConfig(
                source=CJKSourceConfig(
                    path=root / "src.ttf", masters={400: {"wght": 400}}
                ),
                locale_name="CN",
                freeze_feature=freeze_feature,
                output=CJKOutputConfig(dir=root),
            ),
            common_options=CJKCommonBuildOptions(),
            is_builtin=True,
            preset_id="cn",
        )
        runtime_context = make_runtime_context(root)
        runtime_context.src_dir = str(root)
        if use_fea_file:
            from fontTools.subset import Options, Subsetter

            feature_path = Path(runtime_context.feature_file_path(is_italic, True))
            feature_path.parent.mkdir()
            lib = (
                root
                / f"MapleMono-{'Italic' if is_italic else 'Regular'}.ufo"
                / "lib.plist"
            )
            lib.parent.mkdir()
            lib.write_bytes(
                plistlib.dumps(
                    {"public.postscriptNames": {"A-dev": "A", "A-alt-dev": "A.alt"}}
                )
            )
            (feature_path.parent / "punctuation.fea").write_text(
                "lookup PunctuationTW { sub uni3002 by uni3002.tw; } PunctuationTW;\n"
                "feature cpct { lookup PunctuationTW; } cpct;\n"
                "feature cv99 { lookup PunctuationTW; } cv99;\n"
                "feature locl { language ZHT; lookup PunctuationTW; } locl;\n",
                encoding="utf-8",
            )
            (feature_path.parent / "shared.fea").write_text(
                "include(punctuation.fea);\n@Source = [A-dev];\n",
                encoding="utf-8",
            )
            feature_tag = "ss02" if is_italic else "ss01"
            feature_path.write_text(
                "languagesystem DFLT dflt;\n"
                "languagesystem DFLT ZHT;\n"
                "include(shared.fea);\n"
                f"feature {feature_tag} {{ sub @Source by A-alt-dev; }} {feature_tag};\n"
                "feature dlig { sub A-dev A-dev by A-alt-dev; } dlig;\n",
                encoding="utf-8",
            )
            core_path = root / "core.ttf"
            with TTFont(font_path) as core:
                subsetter = Subsetter(Options(glyph_names=True))
                subsetter.populate(glyphs=[".notdef", "A", "A.alt"])
                subsetter.subset(core)
                core.save(core_path)
            result = _merge_cjk_variable_font_job(
                CJKVariableMergeJob(
                    entry=entry,
                    font_config=config,
                    runtime_context=runtime_context,
                    base_path=str(core_path),
                    extra_path=str(font_path),
                    output_dir=str(root),
                    is_italic=is_italic,
                    locale_suffix="CN",
                    merge_nerd_font=False,
                    is_proportional=False,
                )
            )
            self.assertEqual(config.feature_freeze["cv99"], cv99_mode)
            return result

        with TTFont(font_path) as font:
            _apply_cjk_variable_features(
                font, entry, config, runtime_context, is_italic=is_italic
            )
            font.save(out_path)
        return out_path

    def test_kana_composition_in_generated_and_file_based_cjk_fonts(self) -> None:
        from itertools import product

        from fontTools.fontBuilder import FontBuilder

        from scripts.config.base import ResolvedConfig
        from scripts.feature.apply import apply_binary_features
        from scripts.font_ops.fonttools import TTFont
        from scripts.pipeline.cjk.postprocess import (
            postprocess_cjk_extended_static_font,
        )
        from scripts.pipeline.cjk.variable import _apply_cjk_variable_features
        from scripts.tests.pipeline_fixtures import (
            make_builtin_entry,
            make_runtime_context,
            write_test_font,
        )

        samples = {"か゚": "uni304B309A", "あ゙": "uni30423099", "カ゚": "uni30AB309A"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context = make_runtime_context(root)
            context.src_dir = "sources"
            Path(context.output_dir).mkdir()
            entry = make_builtin_entry()
            with TTFont(entry.build_config.feature_font_path) as cjk:
                cjk_names = set(cjk.getGlyphOrder())
                cmap = cjk.getBestCmap()
                assert cmap is not None
            for style in ("Regular", "Italic"):
                italic = style == "Italic"
                contents = (
                    Path(context.src_dir)
                    / f"MapleMono-{style}.ufo/glyphs/contents.plist"
                )
                with contents.open("rb") as stream:
                    latin_names = set(plistlib.load(stream))
                # Compile the complete feature files with the real glyph inventory,
                # without rebuilding outlines for a shaping test.
                order = (".notdef", *sorted((latin_names | cjk_names) - {".notdef"}))
                fixture = root / "fixture.ttf"
                write_test_font(fixture, glyph_order=order, cmap=cmap)
                for variable, from_file in product((False, True), repeat=2):
                    with (
                        self.subTest(style=style, variable=variable, file=from_file),
                        TTFont(fixture) as font,
                    ):
                        config = ResolvedConfig()
                        config.behavior.apply_fea_file = from_file
                        if variable:
                            builder = FontBuilder(font=font)
                            builder.setupFvar([("wght", 100, 400, 800, "Weight")], [])
                            builder.setupGvar({})
                            apply_binary_features(
                                config,
                                font,
                                root,
                                is_italic=italic,
                                is_cn=False,
                                fea_path=context.feature_file_path(italic),
                            )
                            _apply_cjk_variable_features(
                                font, entry, config, context, is_italic=italic
                            )
                        else:
                            postprocess_cjk_extended_static_font(
                                font, entry, config, context, style
                            )
                        output = root / "kana.ttf"
                        targets = {
                            text: font.getGlyphID(name)
                            for text, name in samples.items()
                        }
                        font.save(output)
                        # Italic static outputs may omit glyph names (post format 3).
                        with TTFont(output) as saved:
                            for text, glyph_id in targets.items():
                                self.assertEqual(
                                    self._shape_glyph_names(
                                        output, text, language="ja"
                                    ),
                                    [saved.getGlyphName(glyph_id)],
                                )

    def test_plain_cjk_metrics_are_kept_alongside_proportional_nf_profiles(
        self,
    ) -> None:
        from shutil import copyfile
        from unittest.mock import patch

        from scripts.config.base import ResolvedConfig
        from scripts.font_ops.fonttools import TTFont
        from scripts.pipeline.cjk.variable import build_cjk_variable_profiles
        from scripts.pipeline.plan import BuildPlan
        from scripts.tests.pipeline_fixtures import (
            make_builtin_entry,
            make_runtime_context,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = ResolvedConfig()
            config.metrics.pool_size = 1
            config.nerd_font.enable = True
            config.nerd_font.propo = True
            config.nerd_font.variable = True
            config.behavior.use_cjk_both = True
            config.behavior.cjk_output_format = "variable"
            entry = make_builtin_entry()
            config.cjk.entries = [entry]
            context = make_runtime_context(root)
            fixture = self._build_punctuation_vf(root / "core.ttf")
            with TTFont(fixture) as font:
                font.table("post").isFixedPitch = True
                font.table("OS/2").panose.bProportion = 9
                core = root / "core-with-fixed-metrics.ttf"
                font.save(core)
            for directory, suffix in (
                (Path(context.output_variable), ""),
                (Path(context.output_nf_variable), "-NFP"),
            ):
                directory.mkdir(parents=True)
                for style in ("", "-Italic"):
                    copyfile(
                        core,
                        directory
                        / f"{config.family_name_compact}{suffix}{style}[wght].ttf",
                    )

            # Exercise both the prebuilt NF variable and the inline merge route.
            for reuse_nf in (True, False):
                with (
                    self.subTest(reuse_nf=reuse_nf),
                    patch(
                        "scripts.pipeline.cjk.variable.ensure_cjk_variable_fonts",
                        return_value=(fixture, fixture),
                    ),
                    patch(
                        "scripts.pipeline.cjk.variable.load_nerd_font_variable_source",
                        side_effect=lambda *_args: TTFont(fixture),
                    ) as nf_source,
                ):
                    config.nerd_font.variable = reuse_nf
                    paths = build_cjk_variable_profiles(
                        list(BuildPlan.from_config(config).cjk_targets.values()),
                        config,
                        context,
                        None,
                        None,
                    )
                    self.assertEqual(len(paths), 4)
                    self.assertEqual(
                        {p.parent.name for p in paths},
                        {"Variable-CN", "Variable-NFPropo-CN"},
                    )
                    self.assertEqual(nf_source.call_count, 0 if reuse_nf else 2)
                    for path in paths:
                        is_propo = path.parent.name == "Variable-NFPropo-CN"
                        with TTFont(path) as font:
                            panose = font.table("OS/2").panose
                            self.assertEqual(
                                (
                                    bool(font.table("post").isFixedPitch),
                                    panose.bProportion,
                                ),
                                (False, 0) if is_propo else (True, 9),
                            )

    def test_file_mode_compiles_each_style_and_applies_cjk_freeze(self) -> None:
        from scripts.font_ops.fonttools import TTFont

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for style, mode, preset_freeze, changes_shape, frozen in (
                ("regular", "ignore", None, True, False),
                ("italic", "disable", None, False, False),
                ("regular", "enable", None, True, True),
                ("italic", "disable", "cv99", True, True),
            ):
                with self.subTest(style=style, mode=mode, preset=preset_freeze):
                    italic = style == "italic"
                    output = self._apply_mode(
                        root / f"{style}-{mode}-{preset_freeze}",
                        cv99_mode=mode,
                        freeze_feature=preset_freeze,
                        use_fea_file=True,
                        is_italic=italic,
                    )
                    self.assertEqual(self._shape_glyph_names(output, "A"), ["A"])
                    self.assertEqual(
                        self._shape_glyph_names(
                            output, "A", features={"ss02" if italic else "ss01": True}
                        ),
                        ["A.alt"],
                    )
                    self.assertEqual(
                        self._shape_glyph_names(output, "AA", features={"dlig": True}),
                        ["A.alt"],
                    )
                    self.assertEqual(self._shape_glyph_names(output, "。"), ["uni3002"])
                    self.assertEqual(
                        self._shape_glyph_names(output, "。", features={"cv99": True}),
                        ["uni3002.tw" if changes_shape else "uni3002"],
                    )
                    self.assertEqual(
                        self._shape_glyph_names(output, "。", features={"cpct": True}),
                        ["uni3002.tw"],
                    )
                    self.assertEqual(
                        self._shape_glyph_names(output, "。", language="zh-Hant"),
                        ["uni3002.tw"],
                    )
                    with TTFont(output) as font:
                        for weight in (400, 900):
                            with instantiate_variable_font(
                                font, {"wght": weight}, static=True
                            ) as instance:
                                self.assertEqual(
                                    glyph_coordinates(instance, "uni3002")
                                    == glyph_coordinates(instance, "uni3002.tw"),
                                    frozen,
                                )

    def test_cv99_disable_blocks_harfbuzz_reenable_while_keeping_cpct_and_locl(
        self,
    ) -> None:
        from scripts.font_ops.fonttools import TTFont

        with tempfile.TemporaryDirectory() as tmp:
            out_path = self._apply_mode(Path(tmp), cv99_mode="disable")
            with TTFont(out_path) as font:
                feature_tags = {
                    rec.FeatureTag
                    for rec in font["GSUB"].table.FeatureList.FeatureRecord
                }
            self.assertNotIn("cv99", feature_tags)
            self.assertIn("cpct", feature_tags)
            self.assertIn("locl", feature_tags)

            self.assertEqual(self._shape_glyph_names(out_path, "。"), ["uni3002"])
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", features={"cv99": True}),
                ["uni3002"],
            )
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", features={"cpct": True}),
                ["uni3002.tw"],
            )
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", language="zh-Hant"),
                ["uni3002.tw"],
            )
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", language="zh-HK"),
                ["uni3002.tw"],
            )

    def test_cv99_ignore_defaults_off_and_substitutes_when_explicitly_enabled(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = self._apply_mode(Path(tmp), cv99_mode="ignore")
            self.assertEqual(self._shape_glyph_names(out_path, "。"), ["uni3002"])
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", features={"cv99": True}),
                ["uni3002.tw"],
            )
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", features={"cpct": True}),
                ["uni3002.tw"],
            )
            self.assertEqual(
                self._shape_glyph_names(out_path, "。", language="zh-Hant"),
                ["uni3002.tw"],
            )

    def test_cv99_enable_and_preset_freeze_copy_outlines_and_gvar(self) -> None:
        from scripts.font_ops.fonttools import TTFont

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for label, mode, freeze_feature in (
                ("enable", "enable", None),
                ("preset", "disable", "cv99"),
            ):
                with self.subTest(label=label):
                    out_path = self._apply_mode(
                        root / label,
                        cv99_mode=mode,
                        freeze_feature=freeze_feature,
                    )
                    with TTFont(out_path) as font:
                        self.assertEqual(
                            glyph_coordinates(font, "uni3002"),
                            glyph_coordinates(font, "uni3002.tw"),
                        )
                        self.assertEqual(
                            font["hmtx"].metrics["uni3002"],
                            font["hmtx"].metrics["uni3002.tw"],
                        )
                        self.assertEqual(
                            [
                                (v.axes, list(v.coordinates or ()))
                                for v in font["gvar"].variations["uni3002"]
                            ],
                            [
                                (v.axes, list(v.coordinates or ()))
                                for v in font["gvar"].variations["uni3002.tw"]
                            ],
                        )
                    self.assertEqual(
                        self._shape_glyph_names(
                            out_path, "。", features={"cpct": True}
                        ),
                        ["uni3002.tw"],
                    )
                    self.assertEqual(
                        self._shape_glyph_names(out_path, "。", language="zh-Hant"),
                        ["uni3002.tw"],
                    )

    def test_apply_cjk_variable_features_freezes_non_cjk_preset_feature(
        self,
    ) -> None:
        from dataclasses import replace

        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

        from scripts.config.base import ResolvedConfig
        from scripts.font_ops.fonttools import TTFont
        from scripts.pipeline.cjk.variable import _apply_cjk_variable_features
        from scripts.tests.pipeline_fixtures import (
            make_builtin_entry,
            make_runtime_context,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = self._build_punctuation_vf(root / "core.ttf")
            base_entry = make_builtin_entry()
            entry = replace(
                base_entry,
                build_config=replace(base_entry.build_config, freeze_feature="cv01"),
            )
            config = ResolvedConfig()
            config.behavior.apply_fea_file = False
            context = make_runtime_context(root)
            with TTFont(fixture) as font:
                addOpenTypeFeaturesFromString(
                    font,
                    "feature cv01 { sub uni3002 by uni3002.tw; } cv01;",
                )
                _apply_cjk_variable_features(
                    font, entry, config, context, is_italic=False
                )
                self.assertEqual(
                    glyph_coordinates(font, "uni3002"),
                    glyph_coordinates(font, "uni3002.tw"),
                )
                self.assertEqual(
                    font["hmtx"].metrics["uni3002"],
                    font["hmtx"].metrics["uni3002.tw"],
                )
                self.assertEqual(
                    [
                        (v.axes, list(v.coordinates or ()))
                        for v in font["gvar"].variations["uni3002"]
                    ],
                    [
                        (v.axes, list(v.coordinates or ()))
                        for v in font["gvar"].variations["uni3002.tw"]
                    ],
                )


if __name__ == "__main__":
    unittest.main()
