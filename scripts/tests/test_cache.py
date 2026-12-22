import os
import time
import unittest
from pathlib import Path

from scripts.pipeline.cache import Cache, CompileCache
from scripts.pipeline.selection import Outputs
from scripts.tests.helpers import resolve, scratch
from scripts.utils.files import is_fresh, newest_mtime


def touch(path: Path, ns: int, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, ns=(ns, ns))
    return path


class FreshnessTest(unittest.TestCase):
    def test_output_must_be_newer_than_every_input(self) -> None:
        with scratch() as tmp:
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
        with scratch() as tmp:
            root = Path(tmp)
            empty = touch(root / "empty.ttf", 2_000_000_000, b"")
            self.assertFalse(is_fresh([root / "missing.ttf"], []))
            self.assertFalse(is_fresh([empty], []))
            self.assertFalse(is_fresh([], []))

    def test_missing_inputs_are_ignored(self) -> None:
        with scratch() as tmp:
            output = touch(Path(tmp) / "out.ttf", 2_000_000_000)
            self.assertTrue(is_fresh([output], [Path(tmp) / "nope"]))


class CacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = scratch()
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
        cache = CompileCache(self.cfg)
        raw = touch(Path("fonts/temp/fontmake/ttf/a.ttf"), self.future, b"font")
        products = {"ttf": [raw]}
        self.assertFalse(cache.restore("key", products, []))
        cache.save("key", products)
        raw.unlink()
        self.assertTrue(cache.restore("key", products, []))
        self.assertEqual(raw.read_bytes(), b"font")
        self.assertFalse(cache.restore("other-key", products, []))

    def test_compile_output_overwrite_replaces_previous_entry(self) -> None:
        cache = CompileCache(self.cfg)
        raw = touch(Path("fonts/temp/fontmake/ttf/a.ttf"), self.future, b"v1")
        cache.save("key", {"ttf": [raw]})
        touch(raw, self.future + 1, b"v2")
        cache.save("key", {"ttf": [raw]})
        raw.unlink()
        self.assertTrue(cache.restore("key", {"ttf": [raw]}, []))
        self.assertEqual(raw.read_bytes(), b"v2")

    def test_stale_unrequested_upstream_does_not_invalidate_downstream(self) -> None:
        cfg_a = resolve("--format", "ttf", "--debug")
        cache_a = Cache(cfg_a)
        outputs_a = Outputs(cfg_a, cache_a)
        ttf_a = outputs_a.get("ttf")
        for path in outputs_a.public_files(ttf_a):
            touch(path, self.future)
        cache_a.record("ttf", outputs_a.key(ttf_a))
        cache_a.save()

        cfg_b = resolve("--format", "ttf-autohint", "--debug", "--line-height", "1.2")
        cache_b = Cache(cfg_b)
        outputs_b = Outputs(cfg_b, cache_b)
        hinted_b = outputs_b.get("ttf-autohint")
        for path in outputs_b.public_files(hinted_b):
            touch(path, self.future + 10**9)
        cache_b.record("ttf-autohint", outputs_b.key(hinted_b))
        cache_b.save()

        reloaded = Outputs(cfg_b, Cache(cfg_b))
        self.assertEqual(reloaded.stale(), [])

    def test_upstream_source_change_invalidates_downstream_when_upstream_missing(
        self,
    ) -> None:
        cfg = resolve("--format", "ttf-autohint", "--debug")
        cache = Cache(cfg)
        outputs = Outputs(cfg, cache)
        hinted = outputs.get("ttf-autohint")
        for path in outputs.public_files(hinted):
            touch(path, self.future)
        cache.record("ttf-autohint", outputs.key(hinted))
        cache.save()

        self.assertEqual(Outputs(cfg, Cache(cfg)).stale(), [])
        touch(Path("sources/MapleMono.designspace"), self.future + 10**9)
        self.assertEqual(
            [output.name for output in Outputs(cfg, Cache(cfg)).stale()],
            ["ttf", "ttf-autohint"],
        )


if __name__ == "__main__":
    unittest.main()
