# ruff: noqa: I001
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    InstanceDescriptor,
    SourceDescriptor,
)

from ufo2ft.constants import FILTERS_KEY
from ufoLib2 import Font as UFOFont

from scripts.font_ops.designspace import (
    _apply_designspace_weight_mapping,
    materialize_prepared_source,
    prepare_designspace_source,
    read_canonical_designspace_vertical_metric,
)
from scripts.font_ops.names import INSTANCE_WEIGHT_MAPPING
from scripts.task.designspace.convert import _normalize_source_master_infos


STYLE_DESIGN_WEIGHTS = (
    ("Thin", 100),
    ("ExtraLight", 210),
    ("Light", 320),
    ("Regular", 400),
    ("Medium", 490),
    ("SemiBold", 570),
    ("Bold", 680),
    ("ExtraBold", 800),
)


def make_designspace() -> DesignSpaceDocument:
    designspace = DesignSpaceDocument()
    axis = AxisDescriptor()
    axis.tag = "wght"
    axis.name = "Weight"
    axis.minimum = 100
    axis.maximum = 800
    axis.default = 400
    axis.map = list(
        zip(
            (100, 200, 300, 400, 500, 600, 700, 800),
            (100, 210, 320, 400, 490, 570, 680, 800),
            strict=True,
        )
    )
    designspace.addAxis(axis)

    for style_name, design_weight in (
        ("Thin", 100),
        ("Regular", 400),
        ("ExtraBold", 800),
    ):
        source = SourceDescriptor()
        source.name = f"Fixture {style_name}"
        source.styleName = style_name
        source.location = {"Weight": design_weight}
        source.font = object()
        designspace.addSource(source)

    for style_name, design_weight in STYLE_DESIGN_WEIGHTS:
        instance = InstanceDescriptor()
        instance.name = f"Fixture {style_name}"
        instance.styleName = style_name
        instance.designLocation = {"Weight": design_weight}
        designspace.addInstance(instance)

    return designspace


class WeightMappingTest(unittest.TestCase):
    def test_custom_family_width_metrics_and_weights_are_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = make_designspace()
            for master in doc.sources:
                master.familyName = "Fixture"
                master.path = str(root / f"Fixture-{master.styleName}.ufo")
                with UFOFont() as ufo:
                    ufo.info.familyName = "Fixture"
                    ufo.info.styleMapFamilyName = "Fixture " + str(master.styleName)
                    ufo.info.styleName = master.styleName
                    ufo.info.ascender, ufo.info.descender = 800, -200
                    glyph = ufo.newGlyph("a")
                    glyph.width = 600
                    pen = glyph.getPen()
                    pen.moveTo((120, 0))
                    pen.lineTo((240, 350))
                    pen.lineTo((360, 0))
                    pen.closePath()
                    ufo.features.text = "# fixture"
                    ufo.save(master.path)
                master.font = None
            for inst in doc.instances:
                inst.familyName = "Fixture"
                inst.styleMapFamilyName = "Fixture"
                inst.path = str(root / f"instance_ufos/Fixture-{inst.styleName}.ufo")
            src = root / "Fixture.designspace"
            doc.write(src)
            original = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(
                read_canonical_designspace_vertical_metric(
                    src, "# fixture", family_name="Fixture"
                ),
                (800, -200),
            )
            self.assertIsNone(
                read_canonical_designspace_vertical_metric(
                    src, "# fixture", family_name="Custom Slim"
                )
            )

            prepared = prepare_designspace_source(
                src,
                "regular",
                target_width=500,
                line_height=1.2,
                weight_mapping={**INSTANCE_WEIGHT_MAPPING, "regular": 350, "bold": 650},
                family_name="Custom Slim",
            )
            work = root / "custom"
            copy = DesignSpaceDocument.fromfile(
                materialize_prepared_source(prepared, work)
            )
            self.assertEqual(len(copy.instances), 8)
            self.assertEqual(
                {
                    i.styleName: i.getFullUserLocation(copy)["Weight"]
                    for i in copy.instances
                },
                {
                    "Thin": 100,
                    "ExtraLight": 200,
                    "Light": 300,
                    "Regular": 350,
                    "Medium": 500,
                    "SemiBold": 600,
                    "Bold": 650,
                    "ExtraBold": 800,
                },
            )
            for inst in copy.instances:
                self.assertEqual(inst.name, f"Custom Slim {inst.styleName}")
                self.assertEqual(inst.styleMapFamilyName, "Custom Slim")
                self.assertEqual(
                    Path(str(inst.path)).name, f"CustomSlim-{inst.styleName}.ufo"
                )
            for master in copy.sources:
                self.assertEqual(master.familyName, "Custom Slim")
                path = Path(str(master.path))
                self.assertTrue(path.is_relative_to(work))
                with UFOFont.open(path) as ufo:
                    self.assertEqual(ufo.info.familyName, "Custom Slim")
                    self.assertEqual(
                        ufo.info.styleMapFamilyName, f"Custom Slim {master.styleName}"
                    )
                    self.assertEqual(
                        (ufo.info.ascender, ufo.info.descender), (960, -240)
                    )
                    self.assertEqual(
                        (ufo.info.openTypeHheaAscender, ufo.info.openTypeHheaDescender),
                        (960, -240),
                    )
                    self.assertEqual(
                        (
                            ufo.info.openTypeOS2TypoAscender,
                            ufo.info.openTypeOS2WinDescent,
                        ),
                        (960, 240),
                    )
                    self.assertEqual(ufo["a"].width, 500)
                    self.assertEqual(
                        [p.x for p in ufo["a"].contours[0]], [100, 200, 300]
                    )
            self.assertTrue(all(p.read_bytes() == data for p, data in original.items()))

    def test_regeneration_does_not_reenable_implicit_open_corner_filter(self) -> None:
        master = SourceDescriptor()
        master.font = UFOFont()
        implicit = {
            "name": "eraseOpenCorners",
            "namespace": "glyphsLib.filters",
            "pre": True,
        }
        other = {"name": "AnotherFilter", "pre": True}
        for filters, expected in (([implicit], None), ([implicit, other], [other])):
            with self.subTest(filters=filters):
                master.font.lib[FILTERS_KEY] = filters
                _normalize_source_master_infos(
                    [master], master, Path("Fixture.designspace")
                )
                self.assertEqual(master.font.lib.get(FILTERS_KEY), expected)

    def test_custom_regular_weight_remains_default_master(self) -> None:
        designspace = make_designspace()
        mapping = {
            "thin": 100,
            "extralight": 200,
            "light": 250,
            "regular": 300,
            "medium": 400,
            "semibold": 500,
            "bold": 600,
            "extrabold": 800,
        }

        _apply_designspace_weight_mapping(designspace, mapping)

        axis = designspace.axes[0]
        self.assertEqual(axis.default, 300)
        self.assertEqual(axis.map_forward(axis.default), 400)
        default_source = designspace.findDefault()
        self.assertIsNotNone(default_source)
        assert default_source is not None
        self.assertEqual(default_source.styleName, "Regular")

    def test_non_monotonic_weight_mapping_is_rejected(self) -> None:
        designspace = make_designspace()
        mapping = {
            "thin": 100,
            "extralight": 200,
            "light": 250,
            "regular": 300,
            "medium": 400,
            "semibold": 350,
            "bold": 500,
            "extrabold": 800,
        }

        with self.assertRaisesRegex(
            ValueError,
            "unique and strictly increase from Thin to ExtraBold",
        ):
            _apply_designspace_weight_mapping(designspace, mapping)

    def test_duplicate_weight_mapping_is_rejected(self) -> None:
        designspace = make_designspace()
        mapping = {
            "thin": 100,
            "extralight": 200,
            "light": 250,
            "regular": 300,
            "medium": 400,
            "semibold": 400,
            "bold": 500,
            "extrabold": 800,
        }

        with self.assertRaisesRegex(
            ValueError,
            "unique and strictly increase from Thin to ExtraBold",
        ):
            _apply_designspace_weight_mapping(designspace, mapping)


if __name__ == "__main__":
    unittest.main()
