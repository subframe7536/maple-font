from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

from fontTools.designspaceLib import AxisDescriptor, InstanceDescriptor
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables._g_v_a_r import TupleVariation

from scripts.compare_gftools import (
    ALL_STATIC_STYLES,
    RIBBI_STYLES,
    OperationTiming,
    _extract_compiler_route,
    compare_artifact_dirs,
    compare_font_pair,
    expected_artifact_inventory,
    main,
    parse_and_validate_modes,
    parse_and_validate_styles,
    parse_ninja_graph,
    parse_ninja_log,
    validate_output_inventory,
)

SAMPLE_NINJA = """\
# buildVariable: Build a variable font from a source file
rule buildVariable
  command = python -m gftools.builder.jobrunner fontmake --output-path $out -o $
      variable $fontmake_type $in $args $stamp
  description = buildVariable

rule instantiateUfo
  command = python -m gftools.builder.jobrunner fontmake -i "$instance_name" -o ufo $in $args
  description = instantiateUfo

rule buildTTF
  command = python -m gftools.builder.jobrunner fontmake --output-path $out -o ttf $in $args
  description = buildTTF

rule buildOTF
  command = python -m gftools.builder.jobrunner fontmake --output-path $out -o otf $in $args
  description = buildOTF

build ../fonts/variable/MapleMono[wght].ttf: buildVariable MapleMono.designspace
  args = --filter ... --keep-direction

build instance_ufos/MapleMono-Regular.ufo.json: instantiateUfo $
    MapleMono.designspace
  instance_name = Maple Mono Regular

build ../fonts/ttf/MapleMono-Regular.ttf: buildTTF instance_ufos/MapleMono-Regular.ufo.json
  args = --overlaps-backend pathops

build ../fonts/otf/MapleMono-Regular.otf: buildOTF instance_ufos/MapleMono-Regular.ufo.json
  args = --overlaps-backend pathops --optimize-cff 2
"""

SAMPLE_LOG = """\
# ninja log v5
0	1200	0	../fonts/variable/MapleMono[wght].ttf	abc1
100	900	0	instance_ufos/MapleMono-Regular.ufo.json	abc2
900	2100	0	../fonts/ttf/MapleMono-Regular.ttf	abc3
900	2600	0	../fonts/otf/MapleMono-Regular.otf	abc4
"""


def _build_synthetic_vf(
    dest: Path,
    *,
    delta_dx: int = 40,
    colon_equal_fea: str | None = None,
) -> Path:
    """Build a minimal valid variable TTF with gvar + optional GSUB calt."""
    glyph_order = [".notdef", "colon", "equal", "colon_equal.liga"]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({ord(":"): "colon", ord("="): "equal"})

    glyf: dict[str, object] = {}
    for gname, x1 in (
        (".notdef", 500),
        ("colon", 300),
        ("equal", 500),
        ("colon_equal.liga", 900),
    ):
        pen = TTGlyphPen(None)
        pen.moveTo((100, 0))
        pen.lineTo((100, 700))
        pen.lineTo((x1, 700))
        pen.lineTo((x1, 0))
        pen.closePath()
        glyf[gname] = pen.glyph()
    fb.setupGlyf(glyf)
    fb.setupHorizontalMetrics(dict.fromkeys(glyph_order, (600, 100)))
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "TestMono", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()

    fb.setupFvar(
        axes=[
            AxisDescriptor(
                tag="wght", name="Weight", minimum=100, default=400, maximum=800
            )
        ],
        instances=[
            InstanceDescriptor(styleName="Regular", location={"wght": 400}),
            InstanceDescriptor(styleName="Bold", location={"wght": 700}),
        ],
    )
    font = fb.font
    gvar = cast("Any", newTable("gvar"))
    gvar.version = 1
    gvar.reserved = 0
    gvar.variations = {g: [] for g in glyph_order}
    # 4 outline points + 4 phantom points = 8 points
    gvar.variations["colon"] = [
        TupleVariation(
            {"wght": (0.0, 1.0, 1.0)},
            [
                (0, 0),
                (0, 0),
                (delta_dx, 0),
                (delta_dx, 0),
                (0, 0),
                (0, 0),
                (0, 0),
                (0, 0),
            ],
        )
    ]
    font["gvar"] = gvar

    if colon_equal_fea:
        addOpenTypeFeaturesFromString(font, colon_equal_fea)

    font.save(dest)
    font.close()
    return dest


class CompareGftoolsTest(unittest.TestCase):
    def test_parse_ninja_graph_counts_rules_and_targets(self) -> None:
        summary = parse_ninja_graph(SAMPLE_NINJA)
        self.assertEqual(summary.total_edges, 4)
        self.assertEqual(
            summary.rule_counts,
            {
                "buildOTF": 1,
                "buildTTF": 1,
                "buildVariable": 1,
                "instantiateUfo": 1,
            },
        )
        self.assertEqual(
            summary.target_to_rule["instance_ufos/MapleMono-Regular.ufo.json"],
            "instantiateUfo",
        )
        self.assertIn("--keep-direction", summary.sample_args_by_rule["buildVariable"])

    def test_parse_ninja_log_aggregates_operation_timings(self) -> None:
        summary = parse_ninja_graph(SAMPLE_NINJA)
        timings = parse_ninja_log(SAMPLE_LOG, summary.target_to_rule)
        self.assertEqual(
            timings["buildVariable"],
            OperationTiming(count=1, total_ms=1200, min_ms=1200, max_ms=1200),
        )
        self.assertEqual(
            timings["instantiateUfo"],
            OperationTiming(count=1, total_ms=800, min_ms=800, max_ms=800),
        )
        self.assertEqual(
            timings["buildTTF"],
            OperationTiming(count=1, total_ms=1200, min_ms=1200, max_ms=1200),
        )
        self.assertEqual(
            timings["buildOTF"],
            OperationTiming(count=1, total_ms=1700, min_ms=1700, max_ms=1700),
        )

    def test_parse_ninja_graph_handles_escaped_spaces_and_windows_colons(self) -> None:
        ninja = (
            "rule buildTTF\n"
            "  command = fontmake -o ttf\n"
            "build D$:\\my$ work\\out/ttf\\MapleMono-Regular.ttf: buildTTF $\n"
            "    D$:\\my$ work\\instance_ufos\\MapleMono-Regular.ufo.json\n"
        )
        summary = parse_ninja_graph(ninja)
        self.assertEqual(summary.total_edges, 1)
        self.assertEqual(
            summary.target_to_rule[r"D:\my work\out/ttf\MapleMono-Regular.ttf"],
            "buildTTF",
        )

    def test_style_and_mode_validation_fails_closed(self) -> None:
        self.assertEqual(parse_and_validate_styles(None), (ALL_STATIC_STYLES, False))
        self.assertEqual(
            parse_and_validate_styles("Italic,BoldItalic,Regular,Bold"),
            (RIBBI_STYLES, True),
        )
        self.assertEqual(
            parse_and_validate_styles(",".join(reversed(ALL_STATIC_STYLES))),
            (ALL_STATIC_STYLES, False),
        )
        for bad_styles in (
            "Regular,Italic",
            "Regular,Regular,Bold,Italic",
            "",
            "Regular,,Bold",
        ):
            with self.assertRaises(ValueError):
                parse_and_validate_styles(bad_styles)

        for bad_modes in ("unknown-mode", "candidate,candidate", "warm-partial", ""):
            with self.assertRaises(ValueError):
                parse_and_validate_modes(bad_modes)

        self.assertEqual(main(["--modes", "unknown-mode"]), 2)
        self.assertEqual(
            main(["--styles", "Regular,Italic", "--modes", "candidate"]), 2
        )

    def test_independent_inventory_validation_catches_shared_missing_files_and_webfonts(
        self,
    ) -> None:
        ribbi_full = expected_artifact_inventory(
            RIBBI_STYLES, layout="gftools", include_webfonts=True
        )
        self.assertEqual(len(ribbi_full["variable"]), 2)
        self.assertEqual(len(ribbi_full["ttf"]), 4)
        self.assertEqual(len(ribbi_full["otf"]), 4)
        self.assertEqual(len(ribbi_full["webfonts"]), 6)

        all_full = expected_artifact_inventory(
            ALL_STATIC_STYLES, layout="gftools", include_webfonts=True
        )
        self.assertEqual(len(all_full["webfonts"]), 18)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = root / "ref"
            cand = root / "cand"
            for side in (ref, cand):
                (side / "TTF").mkdir(parents=True)
                _build_synthetic_vf(side / "TTF" / "MapleMono-Regular.ttf")
            expected = {
                "TTF": ["MapleMono-Regular.ttf", "MapleMono-Bold.ttf"],
                "OTF": ["MapleMono-Regular.otf"],
            }
            # Both sides miss MapleMono-Bold.ttf AND the entire OTF directory -> must still fail!
            res = compare_artifact_dirs(
                ref,
                cand,
                (("TTF", "TTF"), ("OTF", "OTF")),
                expected_by_ref_dir=expected,
            )
            self.assertFalse(res["artifact_set_valid"])
            self.assertTrue(
                any("MapleMono-Bold.ttf" in err for err in res["validation_errors"])
            )
            self.assertTrue(
                any(
                    "Missing candidate format dir: OTF" in err
                    for err in res["validation_errors"]
                )
            )
            inv = validate_output_inventory(ref, expected)
            self.assertFalse(inv["valid"])

    def test_compare_font_pair_detects_gvar_delta_mutation_and_gsub_shaping_change(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fea_with_liga = (
                "feature calt {\n  sub colon equal by colon_equal.liga;\n} calt;\n"
            )
            base_vf = _build_synthetic_vf(
                root / "base.ttf", delta_dx=40, colon_equal_fea=fea_with_liga
            )
            same_vf = _build_synthetic_vf(
                root / "same.ttf", delta_dx=40, colon_equal_fea=fea_with_liga
            )
            gvar_mutated_vf = _build_synthetic_vf(
                root / "gvar_mut.ttf", delta_dx=95, colon_equal_fea=fea_with_liga
            )
            gsub_mutated_vf = _build_synthetic_vf(
                root / "gsub_mut.ttf", delta_dx=40, colon_equal_fea=None
            )

            ok = compare_font_pair(base_vf, same_vf)
            self.assertTrue(ok["identical_semantics"], ok["diffs"])

            # Mutating gvar delta with identical tuple count MUST be caught by gvar + vf_instance_geometry
            gvar_diff = compare_font_pair(base_vf, gvar_mutated_vf)
            self.assertFalse(gvar_diff["identical_semantics"])
            self.assertIn("gvar", gvar_diff["diffs"])
            self.assertIn("vf_instance_geometry", gvar_diff["diffs"])

            # Removing colon+equal GSUB ligature MUST be caught by glyph-name shaping probes
            gsub_diff = compare_font_pair(base_vf, gsub_mutated_vf)
            self.assertFalse(gsub_diff["identical_semantics"])
            self.assertIn("shaping_probes", gsub_diff["diffs"])
            self.assertIn("default_calt", gsub_diff["diffs"]["shaping_probes"])
            ref_glyphs = [
                g["glyph"]
                for g in gsub_diff["diffs"]["shaping_probes"]["default_calt"]["ref"]
            ]
            cand_glyphs = [
                g["glyph"]
                for g in gsub_diff["diffs"]["shaping_probes"]["default_calt"]["cand"]
            ]
            self.assertIn("colon_equal.liga", ref_glyphs)
            self.assertNotIn("colon_equal.liga", cand_glyphs)

    def test_extract_compiler_route_and_reject_extra_published_font_dirs(self) -> None:
        self.assertEqual(
            _extract_compiler_route(
                {"base": {"compiler_route": "gftools-raw-recipe"}, "stages": {}}, ""
            ),
            "gftools-raw-recipe",
        )
        self.assertEqual(
            _extract_compiler_route(
                None, "[gftools] Compiler route: gftools-official-provider\n"
            ),
            "gftools-official-provider",
        )
        self.assertEqual(
            parse_and_validate_modes("candidate,candidate-raw"),
            ["candidate", "candidate-raw"],
        )
        with self.assertRaises(ValueError):
            parse_and_validate_modes("candidate-provider")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = {
                "TTF": ["MapleMono-Regular.ttf"],
            }
            (root / "TTF").mkdir()
            (root / "TTF" / "MapleMono-Regular.ttf").write_bytes(b"ttf")
            # Temporary trees and non-font metadata are allowed
            (root / "temp" / "nested").mkdir(parents=True)
            (root / "temp" / "nested" / "scratch.ttf").write_bytes(b"tmp")
            (root / ".cjk-temp").mkdir()
            (root / ".cjk-temp" / "scratch.otf").write_bytes(b"tmp")
            (root / "report.md").write_text("# QA", encoding="utf-8")

            ok_inv = validate_output_inventory(root, expected)
            self.assertTrue(ok_inv["valid"], ok_inv["errors"])
            self.assertEqual(ok_inv["expected_inventory"], expected)

            # Root-level, extra-dir, and deeply nested extra fonts must fail closed
            (root / "stray-root.ttf").write_bytes(b"ttf")
            (root / "WOFF2" / "deep").mkdir(parents=True)
            (root / "WOFF2" / "deep" / "MapleMono-Regular.woff2").write_bytes(b"woff2")
            (root / "TTF" / "nested").mkdir(parents=True)
            (root / "TTF" / "nested" / "extra.ttf").write_bytes(b"ttf")

            inv = validate_output_inventory(root, expected)
            self.assertFalse(inv["valid"])
            joined_errors = " ".join(inv["errors"])
            self.assertIn("stray-root.ttf", joined_errors)
            self.assertIn("WOFF2/deep/MapleMono-Regular.woff2", joined_errors)
            self.assertIn("TTF/nested/extra.ttf", joined_errors)
            self.assertNotIn("scratch.ttf", joined_errors)
            self.assertNotIn("scratch.otf", joined_errors)


if __name__ == "__main__":
    unittest.main()
