from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

from scripts.font_ops.fonttools import load_font
from scripts.pipeline.base import postprocess_static_font
from scripts.pipeline.compiler.googlefonts import (
    _stage_designspace,
    _variable_metadata,
)
from scripts.pipeline.sources import (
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
    def test_staged_style_subset_references_original_ufos(self) -> None:
        from fontTools.designspaceLib import DesignSpaceDocument

        with tempfile.TemporaryDirectory(prefix="source with spaces ") as tmp:
            src = Path("sources/MapleMono.designspace").resolve()
            doc = DesignSpaceDocument.fromfile(src)
            original_paths = [
                Path(source.path) for source in doc.sources if source.path
            ]
            for instance in doc.instances:
                instance.familyName = "My Mono (Slim)"
                if instance.styleName == "Bold":
                    instance.lib["com.schriftgestaltung.export"] = False
            staged = Path(tmp) / "regular.designspace"
            products = _stage_designspace(doc, staged, ["Regular", "Bold"])
            self.assertEqual(list(products.values()), ["MyMono(Slim)-Regular"])
            reread = DesignSpaceDocument.fromfile(staged)
            self.assertEqual(
                [Path(source.path) for source in reread.sources if source.path],
                original_paths,
            )
            self.assertEqual(
                [instance.styleName for instance in reread.instances], ["Regular"]
            )
            instance = reread.instances[0]
            self.assertEqual(instance.name, next(iter(products)))
            self.assertEqual(instance.familyName, "My Mono (Slim)")
            self.assertEqual(list(Path(tmp).iterdir()), [staged])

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
        stat, fvar = _variable_metadata(doc, "regular")
        wght_vals = stat[0]["values"]
        reg_entry = next(v for v in wght_vals if v["name"] == "Regular")
        bold_entry = next(v for v in wght_vals if v["name"] == "Bold")
        self.assertEqual(
            reg_entry, {"name": "Regular", "value": 350, "linkedValue": 650, "flags": 2}
        )
        self.assertEqual(bold_entry, {"name": "Bold", "value": 650})

        self.assertEqual(
            fvar,
            [
                {"name": "Thin", "coordinates": {"wght": 100}},
                {"name": "Regular", "coordinates": {"wght": 350}},
                {"name": "Bold", "coordinates": {"wght": 650}},
                {"name": "ExtraBold", "coordinates": {"wght": 800}},
            ],
        )

    def test_stat_uses_user_coordinates_from_mapped_axis(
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

        stat, _ = _variable_metadata(doc, "regular")
        values = stat[0]["values"]
        self.assertEqual(values[0]["value"], 200)
        self.assertEqual(values[1]["value"], 400)
        self.assertEqual(values[1]["linkedValue"], 700)
        self.assertEqual(values[2]["value"], 700)

    def test_postprocess_static_font_strips_stray_gasp_and_prep_from_otf(self) -> None:
        from typing import Any

        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.t2CharStringPen import T2CharStringPen
        from fontTools.ttLib import newTable
        from fontTools.ttLib.tables import ttProgram

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            font_config = make_font_config()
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
            )
            reloaded = load_font(out_path)
            try:
                self.assertNotIn("gasp", reloaded)
                self.assertNotIn("prep", reloaded)
            finally:
                reloaded.close()
