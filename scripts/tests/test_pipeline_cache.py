from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import patch

from scripts.pipeline.cache import (
    output_snapshot,
    read_cache_record,
    relative_cache_path,
    stage_identity,
    validated_stage_record,
    write_cache_record,
)


class PipelineCacheTest(unittest.TestCase):
    def test_style_subset_preserves_complete_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / "Regular.ttf", root / "Italic.ttf"]
            for path in paths:
                path.write_bytes(b"font")
            full = stage_identity({"target_styles": ["Regular", "Italic"]}, "ttf")
            subset = stage_identity({"target_styles": ["Regular"]}, "ttf")
            record = {
                "stages": {
                    "ttf": {
                        "key": full,
                        "snapshot": output_snapshot(root, "ttf", paths),
                    }
                }
            }
            self.assertIsNotNone(
                validated_stage_record(root, record, "ttf", subset, paths[:1])
            )
            self.assertIsNotNone(
                validated_stage_record(root, record, "ttf", full, paths)
            )
            subset["inputs"]["version"] = "changed"
            self.assertIsNone(
                validated_stage_record(root, record, "ttf", subset, paths[:1])
            )

    def test_record_uses_unix_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "TTF" / "MapleMono-Regular.ttf"
            output.parent.mkdir()
            output.write_bytes(b"font")

            snapshot = output_snapshot(root, "ttf", [output])
            files = list(cast("dict[str,str]", snapshot["files"]))

            self.assertEqual(files, ["TTF/MapleMono-Regular.ttf"])
            self.assertNotIn("\\", files[0])
            self.assertEqual(set(snapshot), {"files"})

    def test_local_cache_stamps_check_size_and_nanosecond_mtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "Variable" / "MapleMono[wght].ttf"
            output.parent.mkdir()
            output.write_bytes(b"first")
            identity = stage_identity({"source": "one"}, "variable")
            record = {
                "base": {},
                "stages": {
                    "variable": {
                        "key": identity,
                        "snapshot": output_snapshot(root, "variable", [output]),
                    }
                },
            }
            saved = output.stat().st_mtime_ns
            output.write_bytes(b"truncated")
            os.utime(output, ns=(saved, saved))
            self.assertIsNone(
                validated_stage_record(root, record, "variable", identity, [output])
            )
            output.write_bytes(b"other")
            os.utime(output, ns=(saved, saved + 1))

            self.assertIsNone(
                validated_stage_record(root, record, "variable", identity, [output])
            )

    def test_validation_returns_an_independent_copy_of_the_stage_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "Variable" / "MapleMono[wght].ttf"
            output.parent.mkdir()
            output.write_bytes(b"font")
            identity = stage_identity({"source": "one"}, "variable")
            stage_record = {
                "key": identity,
                "snapshot": output_snapshot(root, "variable", [output]),
            }
            record = {
                "base": {},
                "stages": {"variable": stage_record},
            }

            validated = validated_stage_record(
                root,
                record,
                "variable",
                identity,
                [output],
            )
            stage_record["snapshot"]["files"] = {}

            self.assertIsNotNone(validated)
            self.assertNotEqual(
                validated["snapshot"],
                stage_record["snapshot"],
            )

    def test_cache_record_is_written_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = {
                "base": {},
                "stages": {},
            }

            write_cache_record(root, record)

            self.assertEqual(read_cache_record(root), record)
            with (
                patch(
                    "scripts.utils.files.json.dump", side_effect=OSError("disk full")
                ),
                self.assertRaises(OSError),
            ):
                write_cache_record(root, {"base": {"new": 1}, "stages": {}})
            self.assertEqual(read_cache_record(root), record)
            self.assertEqual(
                sorted(p.name for p in root.iterdir()), ["build-cache.json"]
            )

    def test_readable_inputs_round_trip_and_one_invalid_stage_rejects_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "Regular.ttf"
            path.write_bytes(b"font")
            key = stage_identity({"config": {"width": "slim"}}, "ttf")
            record = {
                "base": {},
                "stages": {
                    "ttf": {
                        "key": key,
                        "snapshot": output_snapshot(root, "ttf", [path]),
                    }
                },
            }
            write_cache_record(root, record)
            self.assertEqual(read_cache_record(root), record)
            self.assertEqual(key["inputs"]["config"]["width"], "slim")
            write_cache_record(
                root,
                {"base": {}, "stages": {**record["stages"], "otf": {"key": "old"}}},
            )
            self.assertIsNone(read_cache_record(root))
            write_cache_record(root, {"schema": 5, **record})
            self.assertIsNone(read_cache_record(root))

    def test_invalid_structure_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build-cache.json").write_text(
                json.dumps({"stages": {"ttf": {"key": "legacy"}}}),
                encoding="utf-8",
            )

            self.assertIsNone(read_cache_record(root))

    def test_cache_path_rejects_parent_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fonts"
            root.mkdir()

            with self.assertRaises(ValueError):
                relative_cache_path(root, root / ".." / "outside.ttf")


if __name__ == "__main__":
    unittest.main()
