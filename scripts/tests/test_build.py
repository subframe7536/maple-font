"""End to end: build two real fonts in a scratch directory and rebuild from the cache."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.font_ops.fonttools import load_font
from scripts.tests.helpers import ROOT, scratch


def run_build(cwd: Path, *args: str) -> str:
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"}
    result = subprocess.run(
        [sys.executable, str(ROOT / "build.py"), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    if result.returncode:
        raise AssertionError(output)
    return output


class BuildTest(unittest.TestCase):
    def test_debug_ttf_build_and_cache(self) -> None:
        with scratch() as tmp:
            work = Path(tmp)
            # Read the committed sources, write only into the scratch directory.
            (work / "sources").symlink_to(ROOT / "sources")
            config_path = work / "config.json"
            config_path.write_bytes((ROOT / "config.json").read_bytes())
            args = ("--debug", "--format", "ttf")
            fonts = [
                work / "fonts/TTF" / f"MapleMonoDebug-{s}.ttf"
                for s in ("Regular", "Italic")
            ]

            first = run_build(work, *args)
            self.assertIn("Compile ttf with gftools", first)
            self.assertTrue(all(font.stat().st_size > 0 for font in fonts))
            for path, italic in zip(fonts, (False, True), strict=True):
                with load_font(path) as font:
                    self.assertEqual(
                        font.table("head").macStyle & 3, 2 if italic else 0
                    )
                    self.assertEqual(
                        font.table("OS/2").fsSelection & 0x61, 1 if italic else 64
                    )
                    self.assertEqual(
                        font.table("post").italicAngle, -10 if italic else 0
                    )
                    hhea = font.table("hhea")
                    self.assertEqual(
                        (hhea.caretSlopeRise, hhea.caretSlopeRun),
                        (1000, 176) if italic else (1, 0),
                    )
            self.assertFalse((work / "fonts/.cache/temp").exists())

            second = run_build(work, *args)
            self.assertIn("Reuse cached ttf outputs", second)
            self.assertNotIn("gftools", second)

            # A deleted output is rebuilt from the compiled-font cache, not recompiled.
            fonts[0].unlink()
            third = run_build(work, *args)
            self.assertIn("Reuse compiled gftools TTF style", third)
            self.assertTrue(fonts[0].is_file())

            # Another format is built without touching the finished TTFs.
            before = fonts[0].stat().st_mtime_ns
            run_build(work, "--debug", "--format", "ttf,ttf-autohint")
            self.assertTrue(
                (work / "fonts/TTF-AutoHint/MapleMonoDebug-Regular.ttf").is_file()
            )
            self.assertEqual(fonts[0].stat().st_mtime_ns, before)

            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["family_name"] = "Cache Probe"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            changed = run_build(work, *args, "--line-height", "1.2")
            self.assertIn("Reuse compiled gftools TTF style", changed)
            self.assertNotIn("Compile ttf with gftools", changed)
            self.assertFalse(fonts[0].exists())
            with load_font(work / "fonts/TTF/CacheProbeDebug-Regular.ttf") as font:
                self.assertEqual(font["name"].getDebugName(1), "Cache Probe Debug")
                self.assertEqual(font.table("hhea").ascent, 1224)
                self.assertEqual(font.table("OS/2").sTypoAscender, 1224)


if __name__ == "__main__":
    unittest.main()
