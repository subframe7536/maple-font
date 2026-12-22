"""End to end: build two real fonts in a scratch directory and rebuild from the cache."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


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
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # Read the committed sources, write only into the scratch directory.
            (work / "sources").symlink_to(ROOT / "sources")
            (work / "config.json").symlink_to(ROOT / "config.json")
            args = ("--debug", "--format", "ttf")
            fonts = [
                work / "fonts/TTF" / f"MapleMonoDebug-{s}.ttf"
                for s in ("Regular", "Italic")
            ]

            first = run_build(work, *args)
            self.assertIn("Compile ttf with gftools", first)
            self.assertTrue(all(font.stat().st_size > 0 for font in fonts))
            self.assertFalse((work / "fonts/temp").exists())

            second = run_build(work, *args)
            self.assertIn("Reuse cached ttf outputs", second)
            self.assertNotIn("gftools", second)

            # A deleted output is rebuilt from the compiled-font cache, not recompiled.
            fonts[0].unlink()
            third = run_build(work, *args)
            self.assertIn("Reuse compiled gftools outputs", third)
            self.assertTrue(fonts[0].is_file())

            # Another format is built without touching the finished TTFs.
            before = fonts[0].stat().st_mtime_ns
            run_build(work, "--debug", "--format", "ttf,ttf-autohint")
            self.assertTrue(
                (work / "fonts/TTF-AutoHint/MapleMonoDebug-Regular.ttf").is_file()
            )
            self.assertEqual(fonts[0].stat().st_mtime_ns, before)


if __name__ == "__main__":
    unittest.main()
