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
from fontTools.fontBuilder import FontBuilder

from scripts.font_ops.fonttools import TTFont, load_font, newTable
from scripts.pipeline.cache import CompileCache
from scripts.pipeline.compiler import (
    _compile_key,
    _instance_ufo_key,
    compile_fonts,
    compiled_paths,
)
from scripts.pipeline.compiler.gftools import (
    _finalize_variable,
    _stage_designspace,
    _variable_metadata,
    _workspace,
)
from scripts.pipeline.format.otf import Otf
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.format.variable import Variable
from scripts.pipeline.output import base_key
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


class CompileWorkspaceTest(unittest.TestCase):
    def test_checkout_with_spaces_uses_isolated_workspaces(self) -> None:
        with scratch() as tmp:
            checkout = Path(tmp) / "maple font"
            with (
                patch("scripts.pipeline.compiler.gftools.TEMP_DIR", checkout / "temp"),
                _workspace(checkout / "output", "build") as first,
            ):
                self.assertNotIn(" ", str(first))
                marker = first / "marker"
                marker.touch()
                with _workspace(checkout / "output", "build") as second:
                    self.assertNotEqual(first, second)
                    self.assertTrue(marker.exists())
                self.assertFalse(second.exists())
                self.assertTrue(marker.exists())
            self.assertFalse(first.exists())


class CompileMetadataTest(unittest.TestCase):
    def test_custom_family_and_weights_override_builder_metadata(self) -> None:
        cfg = resolve("--format", "variable,ttf")
        cfg.identity.family_name = "My Mono"
        cfg.identity.family_name_compact = "MyMono"
        cfg.weight_mapping.update(regular=350, bold=650)
        font = TTFont()
        font["OS/2"] = newTable("OS/2")
        builder = FontBuilder(font=font)
        builder.setupNameTable({"familyName": "Original"})
        builder.setupFvar(
            [("wght", 100, 350, 800, "Weight")],
            [
                {
                    "location": {"wght": 650},
                    "stylename": "Bold Italic",
                    "postscriptfontname": "Original-BoldItalic",
                }
            ],
        )
        Variable(cfg).update_metadata(font, Path("italic.ttf"))
        names = font["name"]
        self.assertEqual(names.getDebugName(1), "My Mono")
        self.assertEqual(names.getDebugName(6), "MyMono-Italic")
        self.assertEqual(names.getDebugName(25), "MyMonoItalic")
        instance = font["fvar"].instances[0]
        self.assertEqual(
            names.getDebugName(instance.postscriptNameID), "MyMono-BoldItalic"
        )
        self.assertEqual(instance.coordinates["wght"], 650)
        self.assertEqual(font.table("OS/2").usWeightClass, 350)

        cfg.feature.legacy_thin_weight_class = True
        for style, weight in (
            ("Italic", 350),
            ("BoldItalic", 650),
            ("Thin", 250),
            ("ExtraLightItalic", 275),
        ):
            Ttf(cfg).update_metadata(font, Path(f"Original-{style}.ttf"))
            self.assertEqual(names.getDebugName(6), f"MyMono-{style}")
            self.assertEqual(font.table("OS/2").usWeightClass, weight)

    def test_collect_variable_preserves_instance_names_when_remapping(self) -> None:
        with scratch() as tmp:
            source = Path(tmp) / "builder.ttf"
            output = Path(tmp) / "regular.ttf"
            builder = FontBuilder(1000, isTTF=True)
            builder.setupGlyphOrder([".notdef"])
            builder.setupNameTable({"familyName": "Example"})
            builder.setupFvar(
                [("wght", 100, 350, 800, "Weight")],
                [
                    {
                        "location": {"wght": 400},
                        "stylename": "Regular",
                        "postscriptfontname": "Example-Regular",
                    }
                ],
            )
            builder.save(source)
            expected = source.read_bytes()
            _finalize_variable(source, output, {"Regular": 400})
            self.assertEqual(output.read_bytes(), expected)
            self.assertFalse(source.exists())

            source.write_bytes(expected)
            _finalize_variable(source, output, {"Regular": 350})
            with load_font(output) as font:
                instance = font["fvar"].instances[0]
                self.assertEqual(instance.coordinates, {"wght": 350})
                self.assertEqual(
                    font["name"].getDebugName(instance.postscriptNameID),
                    "Example-Regular",
                )
            with self.assertRaisesRegex(ValueError, "Unexpected gftools instances"):
                _finalize_variable(source, output, {"Bold": 650})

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
                fvar,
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
        self.assertEqual(
            _compile_key(full, "ttf", ["Regular"]),
            _compile_key(least, "ttf", ["Regular"]),
        )

    def test_instance_ufo_key_shares_across_formats_and_styles(self) -> None:
        ttf = resolve("--format", "ttf")
        otf = resolve("--format", "otf", "--least-styles", "--line-height", "1.2")
        slim = resolve("--format", "ttf", "--width", "slim")
        self.assertEqual(_instance_ufo_key(ttf), _instance_ufo_key(otf))
        self.assertNotEqual(_instance_ufo_key(ttf), _instance_ufo_key(slim))

    def test_compile_cache_survives_rename_and_line_height_change(self) -> None:
        original = resolve("--format", "variable,ttf,otf", "--least-styles")
        changed = resolve(
            "--format", "variable,ttf,otf", "--least-styles", "--line-height", "1.2"
        )
        changed.identity.family_name = "Cache Probe"
        changed.identity.family_name_compact = "CacheProbe"
        formats = ["variable", "ttf", "otf"]
        self.assertEqual(
            compiled_paths(original, formats), compiled_paths(changed, formats)
        )
        self.assertNotEqual(base_key(original), base_key(changed))
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                products = compiled_paths(original, formats)
                cache = CompileCache(original)
                for fmt in formats:
                    for path in products[fmt]:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(b"cached")
                    if fmt == "ttf":
                        for style, path in zip(
                            Ttf(original).styles_to_build, products[fmt], strict=True
                        ):
                            cache.save(
                                _compile_key(original, fmt, [style]), {fmt: [path]}
                            )
                    else:
                        cache.save(_compile_key(original, fmt), {fmt: products[fmt]})
                    for path in products[fmt]:
                        path.unlink()

                with (
                    patch("scripts.pipeline.compiler.base_inputs", return_value=[]),
                    patch("scripts.pipeline.compiler.preprocess_sources") as prepare,
                    patch("scripts.pipeline.compiler.compile_formats") as builder,
                ):
                    compile_fonts(
                        changed,
                        [Variable(changed), Ttf(changed), Otf(changed)],
                        SynchronousExecutor(),
                    )
                prepare.assert_not_called()
                builder.assert_not_called()
                self.assertTrue(
                    all(
                        p.read_bytes() == b"cached"
                        for group in products.values()
                        for p in group
                    )
                )
            finally:
                os.chdir(previous)

    def test_compile_fonts_restores_cached_format_and_compiles_only_missing(
        self,
    ) -> None:
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                cfg = resolve("--debug", "--format", "variable,ttf")
                future = time.time_ns() + 3_600 * 10**9
                products = compiled_paths(cfg, ["variable", "ttf"])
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
                    patch("scripts.pipeline.compiler.base_inputs", return_value=[]),
                    patch("scripts.pipeline.compiler.preprocess_sources"),
                    patch(
                        "scripts.pipeline.compiler.compile_formats",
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

    def test_ttf_raw_cache_compiles_only_missing_style(self) -> None:
        cfg = resolve("--debug", "--format", "ttf")
        ttf = Ttf(cfg)
        ttf.styles_to_build = ["Regular", "Italic"]
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                regular = compiled_paths(
                    cfg, ["ttf"], styles_by_format={"ttf": ["Regular"]}
                )["ttf"][0]
                regular.parent.mkdir(parents=True, exist_ok=True)
                regular.write_bytes(b"cached-regular")
                future = time.time_ns() + 3_600 * 10**9
                os.utime(regular, ns=(future, future))
                CompileCache(cfg).save(
                    _compile_key(cfg, "ttf", ["Regular"]), {"ttf": [regular]}
                )
                regular.unlink()

                compiled_styles: list[list[str] | None] = []

                def fake_compile(
                    _prepared: object,
                    formats: list[str],
                    *,
                    output_dir: Path,
                    width_transform: tuple[int, int] | None,
                    target_styles: list[str] | None = None,
                    **_kwargs: object,
                ) -> None:
                    del output_dir, width_transform
                    compiled_styles.append(target_styles)
                    assert target_styles is not None
                    for path in compiled_paths(
                        cfg,
                        formats,
                        styles_by_format={"ttf": target_styles},
                    )["ttf"]:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(b"fresh-italic")

                with (
                    patch("scripts.pipeline.compiler.base_inputs", return_value=[]),
                    patch("scripts.pipeline.compiler.preprocess_sources"),
                    patch(
                        "scripts.pipeline.compiler.compile_formats",
                        side_effect=fake_compile,
                    ),
                ):
                    compile_fonts(cfg, [ttf], SynchronousExecutor())

                self.assertEqual(compiled_styles, [["Italic"]])
                self.assertEqual(
                    compiled_paths(
                        cfg,
                        ["ttf"],
                        styles_by_format={"ttf": ["Regular", "Italic"]},
                    )["ttf"][0].read_bytes(),
                    b"cached-regular",
                )
            finally:
                os.chdir(previous)

    def test_googlefonts_keys_and_inputs_follow_the_official_recipe(self) -> None:
        normal = resolve("--format", "variable,ttf,otf", "--no-nf")
        gf = resolve("--googlefonts")
        self.assertNotEqual(
            _compile_key(normal, "variable"), _compile_key(gf, "variable")
        )
        self.assertNotEqual(base_key(normal), base_key(gf))
        self.assertIn(Path("sources/config.yaml"), Variable(gf).inputs())

    def test_googlefonts_ignores_compile_cache(self) -> None:
        gf = resolve("--googlefonts")
        self.assertFalse(gf.cache)
        with scratch() as tmp:
            previous = Path.cwd()
            os.chdir(tmp)
            try:
                calls: list[list[str]] = []

                def fake_googlefonts(
                    _src: Path, _raw: Path, products: dict[str, list[Path]]
                ) -> None:
                    calls.append(sorted(products))
                    for paths in products.values():
                        for path in paths:
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(b"gf-font")

                with (
                    patch(
                        "scripts.pipeline.compiler.compile_googlefonts",
                        side_effect=fake_googlefonts,
                    ),
                    patch(
                        "scripts.pipeline.compiler.CompileCache",
                        side_effect=AssertionError(
                            "CompileCache should not be used for --googlefonts"
                        ),
                    ),
                ):
                    compile_fonts(
                        gf,
                        [Variable(gf), Ttf(gf), Otf(gf)],
                        SynchronousExecutor(),
                    )
                self.assertEqual(calls, [["otf", "ttf", "variable"]])
            finally:
                os.chdir(previous)

    def test_googlefonts_only_sets_language_metadata(self) -> None:
        gf = resolve("--googlefonts")
        with scratch() as tmp:
            root = Path(tmp)
            out_dir = root / "out"
            out_dir.mkdir()
            for stage, filename in (
                (Variable(gf), "regular.ttf"),
                (Ttf(gf), "MapleMono-Regular.ttf"),
                (Otf(gf), "MapleMono-Regular.otf"),
            ):
                with self.subTest(stage=stage.name):
                    raw = root / filename
                    builder = FontBuilder(1000)
                    builder.setupGlyphOrder([".notdef"])
                    builder.setupNameTable({"version": "Version 7.000"})
                    builder.save(raw)
                    output = stage.postprocess_file(raw, out_dir)
                    with load_font(output) as font:
                        self.assertEqual(
                            font["meta"].data,
                            {"dlng": "Latn", "slng": "Latn, Cyrl, Grek"},
                        )
                        self.assertEqual(font["name"].getDebugName(5), "Version 7.000")


if __name__ == "__main__":
    unittest.main()
