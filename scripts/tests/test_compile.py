from __future__ import annotations

import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    InstanceDescriptor,
    SourceDescriptor,
)

from scripts.pipeline.cache import CompileCache
from scripts.pipeline.compile import (
    _compile_key,
    _stage_designspace,
    _variable_metadata,
    compile_fonts,
    raw_products,
)
from scripts.pipeline.format.otf import Otf
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.format.variable import Variable
from scripts.pipeline.outputs import base_key
from scripts.tests.helpers import resolve, scratch
from scripts.utils.process import SynchronousExecutor


def _sample_designspace(
    root: Path, *, family: str = "Maple Mono"
) -> DesignSpaceDocument:
    doc = DesignSpaceDocument()
    axis = AxisDescriptor()
    axis.tag = "wght"
    axis.name = "Weight"
    axis.minimum = 100
    axis.default = 350
    axis.maximum = 800
    axis.map = [(100, 100), (350, 400), (650, 700), (800, 800)]
    doc.addAxis(axis)

    for style, loc in (("Thin", 100), ("Regular", 400), ("ExtraBold", 800)):
        ufo = root / f"MapleMono-{style}.ufo"
        ufo.mkdir(parents=True, exist_ok=True)
        src = SourceDescriptor()
        src.path = str(ufo)
        src.familyName = family
        src.styleName = style
        src.location = {"Weight": loc}
        doc.addSource(src)

    for style, loc in (
        ("Thin", 100),
        ("Regular", 400),
        ("Bold", 700),
        ("ExtraBold", 800),
    ):
        inst = InstanceDescriptor()
        inst.familyName = family
        inst.styleName = style
        inst.location = {"Weight": loc}
        doc.addInstance(inst)
    return doc


class CompileMetadataTest(unittest.TestCase):
    def test_variable_metadata_uses_mapped_user_coordinates(self) -> None:
        with scratch() as tmp:
            doc = _sample_designspace(Path(tmp))
            stat, fvar = _variable_metadata(doc, "regular")
            weight_values = stat[0]["values"]
            regular = next(v for v in weight_values if v["name"] == "Regular")
            self.assertEqual(regular["value"], 350)
            self.assertEqual(regular["linkedValue"], 650)
            self.assertEqual(regular["flags"], 2)
            self.assertEqual(
                {item["name"]: item["coordinates"]["wght"] for item in fvar},
                {"Thin": 100, "Regular": 350, "Bold": 650, "ExtraBold": 800},
            )
            self.assertEqual(
                stat[1]["values"],
                [{"name": "Roman", "value": 0, "linkedValue": 1, "flags": 2}],
            )

    def test_stage_designspace_filters_styles_and_rejects_bad_names(self) -> None:
        with scratch() as tmp:
            root = Path(tmp)
            doc = _sample_designspace(root)
            staged = root / "regular.designspace"
            outputs = _stage_designspace(doc, staged, ["Regular", "Bold"])
            self.assertEqual(
                sorted(outputs.values()), ["MapleMono-Bold", "MapleMono-Regular"]
            )
            self.assertTrue(staged.is_file())

            bad_doc = _sample_designspace(root, family="Maple/Bad")
            with self.assertRaises(ValueError):
                _stage_designspace(bad_doc, root / "bad.designspace", ["Regular"])


class CompileCacheStrategyTest(unittest.TestCase):
    def test_variable_compile_key_ignores_static_style_filter(self) -> None:
        full = resolve("--format", "variable,ttf")
        least = resolve("--format", "variable,ttf", "--least-styles")
        self.assertEqual(
            _compile_key(full, "variable"), _compile_key(least, "variable")
        )
        self.assertNotEqual(_compile_key(full, "ttf"), _compile_key(least, "ttf"))

    def test_compile_fonts_restores_cached_format_and_compiles_only_missing(
        self,
    ) -> None:
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                cfg = resolve("--debug", "--format", "variable,ttf")
                future = time.time_ns() + 3_600 * 10**9
                products = raw_products(cfg, ["variable", "ttf"])
                for path in products["variable"]:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"cached-vf")
                    os.utime(path, ns=(future, future))
                CompileCache(cfg).save(
                    _compile_key(cfg, "variable"), {"variable": products["variable"]}
                )
                for path in products["variable"]:
                    path.unlink()

                compiled_formats: list[list[str]] = []

                def fake_compile(
                    _prepared: object, formats: list[str], **_kwargs: object
                ) -> None:
                    compiled_formats.append(list(formats))
                    for fmt in formats:
                        for path in products[fmt]:
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(b"fresh-ttf")

                with (
                    patch("scripts.pipeline.compile.base_inputs", return_value=[]),
                    patch("scripts.pipeline.compile.prepare_fontmake_sources"),
                    patch(
                        "scripts.pipeline.compile.compile_fontmake_formats",
                        side_effect=fake_compile,
                    ),
                ):
                    compile_fonts(cfg, [Variable(cfg), Ttf(cfg)], SynchronousExecutor())

                self.assertEqual(compiled_formats, [["ttf"]])
                self.assertTrue(
                    all(p.read_bytes() == b"cached-vf" for p in products["variable"])
                )
                self.assertTrue(
                    all(p.read_bytes() == b"fresh-ttf" for p in products["ttf"])
                )
            finally:
                os.chdir(previous)

    def test_googlefonts_skips_postprocess_and_separates_output_key(self) -> None:
        normal = resolve("--format", "variable,ttf,otf", "--no-nf")
        gf = resolve("--googlefonts")
        self.assertEqual(
            _compile_key(normal, "variable"), _compile_key(gf, "variable")
        )
        self.assertNotEqual(base_key(normal), base_key(gf))

        with scratch() as tmp:
            root = Path(tmp)
            raw_vf = root / "regular.ttf"
            raw_ttf = root / "MapleMono-Regular.ttf"
            raw_otf = root / "MapleMono-Regular.otf"
            raw_vf.write_bytes(b"raw-vf")
            raw_ttf.write_bytes(b"raw-ttf")
            raw_otf.write_bytes(b"raw-otf")
            out_dir = root / "out"
            out_dir.mkdir()

            with (
                patch("scripts.pipeline.format.variable.load_font") as vf_load,
                patch("scripts.pipeline.format.ttf.load_font") as static_load,
            ):
                vf_out = Variable(gf).postprocess(raw_vf, out_dir)
                ttf_out = Ttf(gf).postprocess(raw_ttf, out_dir)
                otf_out = Otf(gf).postprocess(raw_otf, out_dir)
            vf_load.assert_not_called()
            static_load.assert_not_called()
            self.assertEqual(vf_out.read_bytes(), b"raw-vf")
            self.assertEqual(ttf_out.read_bytes(), b"raw-ttf")
            self.assertEqual(otf_out.read_bytes(), b"raw-otf")


if __name__ == "__main__":
    unittest.main()
