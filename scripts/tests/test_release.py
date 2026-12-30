from __future__ import annotations

import plistlib
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.task.release import (
    create_release_plan,
    create_release_plans,
    next_font_version,
    publish_release,
    update_source_font_versions,
)
from scripts.tests.helpers import ROOT, scratch


class ReleaseSourceVersionTest(unittest.TestCase):
    def test_font_revision_resets_on_minor_and_advances_on_beta_and_final(self) -> None:
        self.assertEqual(next_font_version("8.9", "8.094", "8.10"), "8.100")
        self.assertEqual(next_font_version("8.9", "8.094", "8.10b1"), "8.101")
        self.assertEqual(next_font_version("8.10b1", "8.101", "8.10b2"), "8.102")
        self.assertEqual(next_font_version("8.10b2", "8.102", "8.10"), "8.103")
        self.assertEqual(next_font_version("8.99", "8.999", "9.0"), "9.000")

    def test_exhausted_beta_still_allows_final_release(self) -> None:
        with (
            patch("scripts.task.release.project_version", return_value="8.10b8"),
            patch("scripts.task.release.read_font_version", return_value="8.108"),
        ):
            plans = create_release_plans()
        self.assertNotIn("pre-minor", plans)
        self.assertEqual(plans["minor"].font_version, "8.109")

    def test_version_updates_every_official_master_and_stages_them(self) -> None:
        with scratch() as directory:
            target = Path(directory)
            source = ROOT / "sources"
            for path in [source / "config.yaml", *source.glob("*.designspace")]:
                shutil.copyfile(path, target / path.name)
            expected = {}
            for path in source.glob("*.ufo/fontinfo.plist"):
                copied = target / path.parent.name / path.name
                copied.parent.mkdir()
                shutil.copyfile(path, copied)
                expected[copied] = dict(
                    plistlib.loads(path.read_bytes()), versionMajor=8, versionMinor=5
                )

            files = update_source_font_versions("8.005", target / "config.yaml")
            self.assertEqual(set(files), set(expected))
            for path, data in expected.items():
                self.assertEqual(plistlib.loads(path.read_bytes()), data)

            plan = create_release_plan(
                "pre-major", current_version="8.0b4", current_font_version="8.004"
            )
            with patch("scripts.task.release.git_release_commit") as publish:
                publish_release(plan, files)
            tag, staged = publish.call_args.args
            self.assertEqual(tag, "v8.0-beta.5")
            self.assertTrue({"config.json", *map(str, expected)}.issubset(staged))
