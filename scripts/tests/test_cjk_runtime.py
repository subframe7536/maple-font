import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

from scripts.cjk.builder.runner import _resolve_cjk_pool_size
from scripts.cjk.instances import StaticFontCache
from scripts.tests.helpers import scratch
from scripts.utils.process import CI_ENVIRONMENTS

if TYPE_CHECKING:
    from scripts.font_ops.names import FontNameConfig


def _clean_ci_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in CI_ENVIRONMENTS}


class _FakeFont:
    def __init__(self, name: str, events: list[str]) -> None:
        self.name = name
        self.events = events
        self.closed = False

    def close(self) -> None:
        self.closed = True
        self.events.append(f"close:{self.name}")


class _FakeFontLoader:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.fonts: dict[str, _FakeFont] = {}

    def load(self, path: str, *, decompile: bool) -> _FakeFont:
        del decompile
        name = Path(path).name
        self.events.append(f"load:{name}")
        font = _FakeFont(name, self.events)
        self.fonts[path] = font
        return font


class CJKRuntimeLimitsTest(unittest.TestCase):
    def tearDown(self) -> None:
        StaticFontCache.clear()

    def test_pool_size_is_single_worker_in_ci(self) -> None:
        font_config = cast("FontNameConfig", SimpleNamespace(pool_size=8))
        with (
            patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=False),
            patch("scripts.cjk.builder.runner.cpu_count", return_value=8),
        ):
            self.assertEqual(_resolve_cjk_pool_size(font_config), 1)

    def test_pool_size_keeps_parallelism_outside_ci(self) -> None:
        font_config = cast("FontNameConfig", SimpleNamespace(pool_size=4))
        with (
            patch.dict(os.environ, _clean_ci_env(), clear=True),
            patch("scripts.cjk.builder.runner.cpu_count", return_value=8),
        ):
            self.assertEqual(_resolve_cjk_pool_size(font_config), 8)

    def test_static_font_cache_evicts_regular_before_loading_italic_in_ci(self) -> None:
        with scratch() as tmp:
            regular = Path(tmp) / "regular.ttf"
            italic = Path(tmp) / "italic.ttf"
            regular.write_bytes(b"regular")
            italic.write_bytes(b"italic")

            events: list[str] = []
            loader = _FakeFontLoader(events)
            with (
                patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=False),
                patch("scripts.cjk.instances.load_font", side_effect=loader.load),
                patch("scripts.cjk.instances.drop_font_tables"),
            ):
                StaticFontCache.get(str(regular))
                StaticFontCache.get(str(italic))
                self.assertEqual(len(StaticFontCache._fonts()), 1)
                self.assertIn(str(italic), StaticFontCache._fonts())
                self.assertEqual(
                    events,
                    ["load:regular.ttf", "close:regular.ttf", "load:italic.ttf"],
                )
                self.assertTrue(loader.fonts[str(regular)].closed)
                self.assertFalse(loader.fonts[str(italic)].closed)

    def test_static_font_cache_keeps_pair_outside_ci(self) -> None:
        with scratch() as tmp:
            regular = Path(tmp) / "regular.ttf"
            italic = Path(tmp) / "italic.ttf"
            regular.write_bytes(b"regular")
            italic.write_bytes(b"italic")

            events: list[str] = []
            loader = _FakeFontLoader(events)
            with (
                patch.dict(os.environ, _clean_ci_env(), clear=True),
                patch("scripts.cjk.instances.load_font", side_effect=loader.load),
                patch("scripts.cjk.instances.drop_font_tables"),
            ):
                StaticFontCache.get(str(regular))
                StaticFontCache.get(str(italic))
                self.assertEqual(len(StaticFontCache._fonts()), 2)
                self.assertEqual(events, ["load:regular.ttf", "load:italic.ttf"])
                self.assertFalse(loader.fonts[str(regular)].closed)


if __name__ == "__main__":
    unittest.main()
