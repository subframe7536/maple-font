import os
import tempfile
import time
import unittest
from pathlib import Path

from scripts.pipeline.cache import Cache
from scripts.tests.helpers import resolve
from scripts.utils.files import is_fresh, newest_mtime


def touch(path: Path, ns: int, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, ns=(ns, ns))
    return path


class FreshnessTest(unittest.TestCase):
    def test_output_must_be_newer_than_every_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old, new = 1_000_000_000, 2_000_000_000
            source = touch(root / "src" / "a.txt", old)
            os.utime(root / "src", ns=(old, old))  # directories count as inputs too
            output = touch(root / "out.ttf", new)
            self.assertTrue(is_fresh([output], [root / "src"]))
            touch(source, new + 1)
            self.assertFalse(is_fresh([output], [root / "src"]))
            self.assertEqual(newest_mtime([source]), new + 1)

    def test_missing_or_empty_outputs_are_never_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty = touch(root / "empty.ttf", 2_000_000_000, b"")
            self.assertFalse(is_fresh([root / "missing.ttf"], []))
            self.assertFalse(is_fresh([empty], []))
            self.assertFalse(is_fresh([], []))

    def test_missing_inputs_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = touch(Path(tmp) / "out.ttf", 2_000_000_000)
            self.assertTrue(is_fresh([output], [Path(tmp) / "nope"]))


class CacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.previous = Path.cwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.previous)
        self.cfg = resolve("--format", "ttf")
        # Newer than anything in scripts/, so only the key and the inputs matter.
        self.future = time.time_ns() + 3_600 * 10**9

    def test_valid_needs_matching_key_and_fresh_files(self) -> None:
        cache = Cache(self.cfg)
        font = touch(Path("fonts/TTF/a.ttf"), self.future)
        self.assertFalse(cache.valid("ttf", "k1", [font], []))
        cache.record("ttf", "k1")
        cache.save()
        reloaded = Cache(self.cfg)
        self.assertTrue(reloaded.valid("ttf", "k1", [font], []))
        self.assertFalse(reloaded.valid("ttf", "k2", [font], []))

    def test_newer_input_makes_an_output_stale(self) -> None:
        cache = Cache(self.cfg)
        font = touch(Path("fonts/TTF/a.ttf"), self.future)
        source = touch(Path("sources/a.ufo"), self.future + 10**9)
        cache.record("ttf", "k")
        self.assertFalse(cache.valid("ttf", "k", [font], [source]))

    def test_disabled_cache_never_hits(self) -> None:
        cache = Cache(resolve("--format", "ttf", "--no-cache"))
        font = touch(Path("fonts/TTF/a.ttf"), self.future)
        cache.record("ttf", "k")
        self.assertFalse(cache.valid("ttf", "k", [font], []))

    def test_compile_output_round_trips(self) -> None:
        cache = Cache(self.cfg)
        raw = touch(Path("fonts/temp/fontmake/ttf/a.ttf"), self.future, b"font")
        products = {"ttf": [raw]}
        self.assertFalse(cache.restore_compile("key", products, []))
        cache.save_compile("key", products)
        raw.unlink()
        self.assertTrue(cache.restore_compile("key", products, []))
        self.assertEqual(raw.read_bytes(), b"font")
        self.assertFalse(cache.restore_compile("other-key", products, []))


if __name__ == "__main__":
    unittest.main()
