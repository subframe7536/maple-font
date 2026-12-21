from __future__ import annotations

import shlex
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING

from glyphsLib import load
from glyphsLib.classes import (
    GSComponent,
    GSFeature,
    GSFont,
    GSFontMaster,
    GSGlyph,
    GSInstance,
    GSLayer,
    GSNode,
    GSPath,
)
from ufo2ft.filters import loadFilterFromString

from scripts.config.base import ResolvedConfig
from scripts.feature.apply import apply_binary_features
from scripts.font_ops.designspace import (
    SourceStyle,
    materialize_prepared_source,
    prepare_designspace_source,
)
from scripts.font_ops.fonttools import instantiate_variable_font, load_font
from scripts.font_ops.names import INSTANCE_WEIGHT_MAPPING
from scripts.font_ops.opentype import alias_codepoints
from scripts.font_ops.transform import SmartWidthThickenFilter
from scripts.pipeline.compile import compile_fontmake_formats
from scripts.pipeline.compiler.googlefonts import _provider_extra_fontmake_args
from scripts.pipeline.sources import FontmakeBuildContext, PreparedFontmakeSource
from scripts.task.designspace import (
    convert_glyphs_source,
    prepare_static_source,
    write_designspace_source,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ufoLib2 import Font as UFOFont

    from scripts.pipeline.plan import BaseCompileFormat


def write_glyphs_fixture(
    path: Path,
    glyph_layers: dict[str, tuple[str, ...]],
) -> None:
    font = GSFont()
    font.familyName = "Fixture"
    masters: dict[str, GSFontMaster] = {}
    for name, weight in (("Thin", 100), ("Regular", 400), ("ExtraBold", 800)):
        master = GSFontMaster()
        master.name = name
        master.weightValue = weight
        font.masters.append(master)
        masters[name] = master

    instance = GSInstance()
    instance.name = "Regular"
    instance.weightValue = 400
    font.instances.append(instance)

    for glyph_name, layer_names in glyph_layers.items():
        glyph = GSGlyph(glyph_name)
        if len(glyph_name) == 1:
            glyph.unicode = f"{ord(glyph_name):04X}"
        for layer_name in layer_names:
            master = masters[layer_name]
            layer = GSLayer()
            layer.layerId = master.id
            layer.associatedMasterId = master.id
            layer.width = 600
            glyph.layers.append(layer)
        font.glyphs.append(glyph)

    font.save(path)


def prepare_glyphs_fixture(
    source_path: Path,
    style: SourceStyle,
    target_width: int | None = None,
    original_ref_width: int = 600,
    weight_mapping: dict[str, int] | None = None,
    line_height: float = 1,
):
    prepared = prepare_static_fixture(source_path, style)
    if prepared.errors:
        raise AssertionError(prepared.errors)
    designspace_path = write_designspace_source(
        prepared,
        source_path.parent / f"{source_path.stem}-generated",
        source_path.with_suffix(".designspace").name,
    )
    return prepare_designspace_source(
        designspace_path,
        style,
        target_width=target_width,
        original_ref_width=original_ref_width,
        weight_mapping=weight_mapping,
        line_height=line_height,
    )


def prepare_static_fixture(source_path: Path, style: SourceStyle):
    return prepare_static_source(convert_glyphs_source(source_path, style))


def build_source(
    root: Path,
    designspace: Path,
    formats: tuple[BaseCompileFormat, ...],
    style: SourceStyle = "regular",
    target_styles: list[str] | None = None,
    width_transform: tuple[int, int] | None = None,
) -> Path:
    context = FontmakeBuildContext(
        root,
        root / "variable",
        root / "ttf",
        root / "otf",
        (PreparedFontmakeSource(style, str(designspace), (0, 0)),),
        width_transform,
    )
    compile_fontmake_formats(
        context,
        formats,
        target_styles=target_styles,
        production_names=False,
        worker_budget=2,
    )
    return context.raw_variable_dir / f"{style}.ttf"


def compile_fixture(source_path: Path, style: SourceStyle) -> Path:
    prepared = prepare_glyphs_fixture(source_path, style)
    designspace = materialize_prepared_source(prepared, source_path.parent / "prepared")
    return build_source(source_path.parent, designspace, ("variable", "ttf"), style)


class DesignspaceVariableSourceTest(unittest.TestCase):
    def assert_ufo_readers_closed(self, fonts: Sequence[UFOFont | None]) -> None:
        for font in fonts:
            self.assertIsNotNone(font)
            assert font is not None
            reader = font._reader
            self.assertIsNotNone(reader)
            assert reader is not None
            self.assertTrue(reader.fs.isclosed())

    def test_prepare_sets_build_metadata_on_every_ufo_master(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {".notdef": ("Thin", "Regular", "ExtraBold")},
            )

            prepared = prepare_glyphs_fixture(
                source_path,
                "regular",
                line_height=1.2,
            )

            self.assertEqual(prepared.vertical_metric, (800, -200))
            for source in prepared.designspace.sources:
                assert source.font is not None
                info = source.font.info
                self.assertIs(info.postscriptIsFixedPitch, True)
                self.assertEqual(info.openTypeOS2Panose, [2, 0, 0, 9, 0, 0, 0, 0, 0, 0])
                assert info.openTypeGaspRangeRecords is not None
                self.assertEqual(
                    dict(info.openTypeGaspRangeRecords[0]),
                    {
                        "rangeMaxPPEM": 65535,
                        "rangeGaspBehavior": [0, 1, 2, 3],
                    },
                )
                self.assertEqual(info.openTypeHheaAscender, 960)
                self.assertEqual(info.openTypeHheaDescender, -240)
                self.assertEqual(info.openTypeOS2TypoAscender, 960)
                self.assertEqual(info.openTypeOS2TypoDescender, -240)
                self.assertEqual(info.openTypeOS2WinAscent, 960)
                self.assertEqual(info.openTypeOS2WinDescent, 240)

    def test_materializing_prepared_source_closes_every_ufo_reader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path = root / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {".notdef": ("Thin", "Regular", "ExtraBold")},
            )
            prepared = prepare_glyphs_fixture(source_path, "regular")
            fonts = [source.font for source in prepared.designspace.sources]

            materialize_prepared_source(prepared, root / "prepared")

            self.assert_ufo_readers_closed(fonts)
            self.assertTrue(
                all(source.font is None for source in prepared.designspace.sources)
            )

    def test_fontmake_preserves_variable_metadata_with_static_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path = root / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {".notdef": ("Thin", "Regular", "ExtraBold")},
            )
            with source_path.open(encoding="utf-8") as source_file:
                glyphs_font = load(source_file)
            instance = GSInstance()
            instance.name = "ExtraLight"
            instance.weightValue = 200
            glyphs_font.instances.append(instance)
            glyphs_font.save(source_path)

            prepared = prepare_glyphs_fixture(
                source_path,
                "regular",
                weight_mapping={**INSTANCE_WEIGHT_MAPPING, "extralight": 275},
                line_height=1.2,
            )
            designspace_path = materialize_prepared_source(
                prepared,
                root / "prepared",
            )
            output_path = build_source(
                root, designspace_path, ("variable", "ttf"), target_styles=["Regular"]
            )
            self.assertEqual(
                sorted(path.name for path in (root / "ttf").glob("*.ttf")),
                ["Fixture-Regular.ttf"],
            )

            generated = load_font(output_path)
            instances = {
                generated["name"].getDebugName(item.subfamilyNameID): item
                for item in generated["fvar"].instances
            }
            os2 = generated.table("OS/2")
            post = generated.table("post")
            self.assertEqual(set(instances), {"Regular", "ExtraLight"})
            self.assertEqual(instances["ExtraLight"].coordinates["wght"], 275)
            self.assertTrue(post.isFixedPitch)
            self.assertEqual(os2.panose.bFamilyType, 2)
            self.assertEqual(os2.panose.bProportion, 9)
            self.assertEqual(generated["gasp"].gaspRange, {65535: 15})
            self.assertEqual(generated["hhea"].ascent, 960)
            self.assertEqual(generated["hhea"].descent, -240)
            self.assertEqual(os2.sTypoAscender, 960)
            self.assertEqual(os2.sTypoDescender, -240)
            self.assertEqual(os2.usWinAscent, 960)
            self.assertEqual(os2.usWinDescent, 240)
            self.assertEqual(generated["hhea"].advanceWidthMax, 600)
            self.assertEqual(os2.xAvgCharWidth, 600)
            self.assertNotEqual(generated["head"].yMax, 960)
            self.assertNotEqual(generated["head"].yMin, -240)
            generated.close()

    def test_static_source_does_not_add_runtime_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {"K": ("Thin", "Regular", "ExtraBold")},
            )

            prepared = prepare_static_fixture(source_path, "regular")

            for source in prepared.designspace.sources:
                assert source.font is not None
                self.assertIn(0x004B, source.font["K"].unicodes)
                self.assertNotIn(0x212A, source.font["K"].unicodes)

    def test_runtime_aliases_include_configured_extras_only(self) -> None:
        from scripts.tests.pipeline_fixtures import write_test_font

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "Fixture.ttf"
            write_test_font(
                output_path, glyph_order=(".notdef", "K"), cmap={0x004B: "K"}
            )
            with load_font(output_path) as font:
                alias_codepoints(font, {0xE000: 0x004B})
                cmap = font.getBestCmap()
                assert cmap is not None
                self.assertNotIn(0x212A, cmap)
                self.assertEqual(cmap[0xE000], "K")

    def test_missing_regular_layer_is_a_fatal_source_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "Fixture.glyphs"
            write_glyphs_fixture(source_path, {"orphan": ("Thin",)})

            prepared = prepare_static_fixture(source_path, "regular")

            self.assertEqual(
                prepared.errors,
                (
                    {
                        "glyph": "orphan",
                        "kind": "missing_regular_master_layer",
                        "available_masters": ["Thin"],
                        "missing_masters": ["Regular", "ExtraBold"],
                    },
                ),
            )

    def test_incompatible_components_are_reported_without_console_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {
                    "baseOne": ("Thin", "Regular", "ExtraBold"),
                    "baseTwo": ("Thin", "Regular", "ExtraBold"),
                    "target": ("Thin", "Regular", "ExtraBold"),
                },
            )
            with source_path.open(encoding="utf-8") as source_file:
                font = load(source_file)
            target = font.glyphs["target"]
            assert target is not None
            master = font.masters[-1]
            assert master is not None
            for layer in target.layers:
                component_name = (
                    "baseTwo" if layer.associatedMasterId == master.id else "baseOne"
                )
                layer.components.append(GSComponent(component_name))
            font.save(source_path)

            prepared = prepare_static_fixture(source_path, "regular")

            self.assertEqual(
                prepared.errors,
                (
                    {
                        "glyph": "target",
                        "kind": "incompatible_masters",
                        "details": [
                            "component 0 base glyph: "
                            "Thin=baseOne, Regular=baseOne, ExtraBold=baseTwo"
                        ],
                    },
                ),
            )

    def test_incompatible_contours_are_reported_for_every_glyph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {
                    "first": ("Thin", "Regular", "ExtraBold"),
                    "second": ("Thin", "Regular", "ExtraBold"),
                },
            )
            with source_path.open(encoding="utf-8") as source_file:
                font = load(source_file)
            master = font.masters[-1]
            assert master is not None
            for glyph_name in ("first", "second"):
                glyph = font.glyphs[glyph_name]
                assert glyph is not None
                layer = glyph.layers[master.id]
                contour = GSPath()
                contour.nodes.extend(
                    (
                        GSNode((0, 0)),
                        GSNode((100, 0)),
                        GSNode((100, 100)),
                        GSNode((0, 100)),
                    )
                )
                contour.closed = True
                layer.paths.append(contour)
            font.save(source_path)

            prepared = prepare_static_fixture(source_path, "regular")

            self.assertEqual(
                [(error["glyph"], error["details"]) for error in prepared.errors],
                [
                    ("first", ["number of contours"]),
                    ("second", ["number of contours"]),
                ],
            )

    def test_fontmake_generates_variable_font_with_source_glyph_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source_path = tmp_path / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {
                    ".notdef": ("Thin", "Regular", "ExtraBold"),
                    "A.alt": ("Thin", "Regular", "ExtraBold"),
                },
            )
            with source_path.open(encoding="utf-8") as source_file:
                font = load(source_file)
            font.features.append(GSFeature("liga", "sub A.alt by A.alt;"))
            font.save(source_path)

            output_path = compile_fixture(source_path, "regular")
            generated = load_font(output_path)
            axis = generated["fvar"].axes[0]
            self.assertEqual(
                (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue),
                ("wght", 100, 400, 800),
            )
            self.assertIn("A.alt", generated.getGlyphOrder())
            self.assertNotIn("GSUB", generated.keys())

            feature_path = tmp_path / "project.fea"
            feature_path.write_text(
                "feature liga { sub A.alt by A.alt; } liga;",
                encoding="utf-8",
            )
            config = ResolvedConfig()
            config.behavior.apply_fea_file = True
            apply_binary_features(
                config=config,
                font=generated,
                issue_fea_dir=tmp_path,
                is_italic=False,
                is_cn=False,
                fea_path=str(feature_path),
            )
            self.assertIn("GSUB", generated.keys())

    def test_fontmake_compiles_static_ttf_and_source_native_otf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path = root / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path,
                {
                    ".notdef": ("Thin", "Regular", "ExtraBold"),
                    "A": ("Thin", "Regular", "ExtraBold"),
                },
            )
            prepared = prepare_glyphs_fixture(source_path, "regular")

            designspace_path = materialize_prepared_source(prepared, root / "prepared")
            build_source(root, designspace_path, ("ttf", "otf"))
            ttf = load_font(root / "ttf" / "Fixture-Regular.ttf")
            otf = load_font(root / "otf" / "Fixture-Regular.otf")
            self.assertIn("glyf", ttf.keys())
            self.assertNotIn("CFF ", ttf.keys())
            self.assertEqual(ttf["gasp"].gaspRange, {65535: 15})
            self.assertEqual(ttf.table("maxp").maxZones, 1)
            self.assertFalse({"cvt ", "fpgm"} & set(ttf.keys()))
            self.assertEqual(
                ttf.table("prep").program.getBytecode(), bytes.fromhex("b801ff85b0048d")
            )
            self.assertEqual(
                sum(
                    len(glyph.program.getBytecode())
                    for glyph in ttf["glyf"].glyphs.values()
                    if hasattr(glyph, "program")
                ),
                0,
            )
            self.assertEqual(otf.sfntVersion, "OTTO")
            self.assertIn("CFF ", otf.keys())
            self.assertNotIn("glyf", otf.keys())
            self.assertEqual(ttf.getGlyphOrder(), otf.getGlyphOrder())
            self.assertEqual(
                {name: width for name, (width, _) in ttf["hmtx"].metrics.items()},
                {name: width for name, (width, _) in otf["hmtx"].metrics.items()},
            )
            ttf.close()
            otf.close()

    def test_width_thickening_is_a_post_conversion_filter(self) -> None:
        args = _provider_extra_fontmake_args(
            production_names=True, width_transform=(500, 600)
        )
        width_filter = loadFilterFromString(shlex.split(args)[-1])
        self.assertIsInstance(width_filter, SmartWidthThickenFilter)
        self.assertFalse(width_filter.pre)
        self.assertEqual(width_filter.options.target_width, 500)
        self.assertEqual(width_filter.options.original_ref_width, 600)

    def test_slim_width_compiles_production_variable_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepared = prepare_designspace_source(
                "sources/MapleMono.designspace",
                "regular",
                target_width=500,
                original_ref_width=600,
            )
            designspace_path = materialize_prepared_source(
                prepared,
                root / "prepared",
            )

            output_path = build_source(
                root, designspace_path, ("variable",), width_transform=(500, 600)
            )

            variable_font = load_font(output_path)
            try:
                self.assertEqual(len(variable_font["fvar"].instances), 8)
                stat_values = [
                    value
                    for value in variable_font["STAT"].table.AxisValueArray.AxisValue
                    if value.AxisIndex == 0
                ]
                self.assertEqual(len(stat_values), 8)
                self.assertEqual(
                    {
                        variable_font["name"].getDebugName(value.ValueNameID)
                        for value in stat_values
                    },
                    {
                        "Thin",
                        "ExtraLight",
                        "Light",
                        "Regular",
                        "Medium",
                        "SemiBold",
                        "Bold",
                        "ExtraBold",
                    },
                )
                for coordinate in (100, 400, 800):
                    instance = instantiate_variable_font(
                        variable_font,
                        {"wght": coordinate},
                    )
                    try:
                        widths = {
                            width for width, _ in instance["hmtx"].metrics.values()
                        }
                        self.assertLessEqual(widths, {0, 500})
                    finally:
                        instance.close()
            finally:
                variable_font.close()

    def test_builder_emits_italic_stat_and_full_fvar(self) -> None:
        with tempfile.TemporaryDirectory(prefix="Maple build with spaces ") as tmp:
            source_path = Path(tmp) / "Fixture.glyphs"
            write_glyphs_fixture(
                source_path, {".notdef": ("Thin", "Regular", "ExtraBold")}
            )
            output_path = compile_fixture(source_path, "italic")
            with load_font(output_path) as font:
                stat = font["STAT"].table
                self.assertEqual(
                    [axis.AxisTag for axis in stat.DesignAxisRecord.Axis],
                    ["wght", "ital"],
                )
                self.assertEqual(
                    [
                        (value.AxisIndex, value.Value)
                        for value in stat.AxisValueArray.AxisValue
                    ],
                    [(0, 400.0), (1, 1.0)],
                )
                self.assertEqual(
                    [
                        font["name"].getDebugName(value.ValueNameID)
                        for value in stat.AxisValueArray.AxisValue
                    ],
                    ["Regular", "Italic"],
                )
                self.assertEqual(
                    [instance.coordinates for instance in font["fvar"].instances],
                    [{"wght": 400}],
                )
