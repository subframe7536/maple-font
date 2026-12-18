from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.compare_gftools import (
    OperationTiming,
    compare_artifact_dirs,
    parse_ninja_graph,
    parse_ninja_log,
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

    def test_compare_artifact_dirs_fails_on_missing_format_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = root / "ref"
            cand = root / "cand"
            (ref / "TTF").mkdir(parents=True)
            (ref / "OTF").mkdir(parents=True)
            (cand / "TTF").mkdir(parents=True)
            (ref / "TTF" / "a.ttf").write_bytes(b"")
            (ref / "OTF" / "a.otf").write_bytes(b"")
            res = compare_artifact_dirs(ref, cand, (("TTF", "TTF"), ("OTF", "OTF")))
            self.assertFalse(res["artifact_set_valid"])
            self.assertTrue(
                any(
                    "Missing candidate format dir: OTF" in err
                    for err in res["validation_errors"]
                )
            )


if __name__ == "__main__":
    unittest.main()
