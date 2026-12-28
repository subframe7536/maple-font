"""Check that a changed CJK master reaches the final static font."""

import json
import unittest
from pathlib import Path

from scripts.font_ops.fonttools import load_font
from scripts.tests.cjk_fixture import write_tiny_cjk_vf
from scripts.tests.helpers import ROOT, scratch
from scripts.tests_e2e.helpers import run_build


def _glyph_xmin(font_path: Path, codepoint: int = 0x4E01) -> int:
    with load_font(font_path) as font:
        cmap = font.getBestCmap()
        assert cmap is not None
        glyph_name = cmap[codepoint]
        glyf = font["glyf"]
        glyph = glyf[glyph_name]
        glyph.recalcBounds(glyf)
        return int(glyph.xMin)


def _setup_workspace(work: Path) -> Path:
    sources = work / "sources"
    sources.mkdir()
    for item in (ROOT / "sources").iterdir():
        if item.name == "cjk":
            continue
        (sources / item.name).symlink_to(item)
    cjk_dir = sources / "cjk"
    cjk_dir.mkdir()
    for name in ("cjk_schema.json", "variable-source"):
        (cjk_dir / name).symlink_to(ROOT / "sources/cjk" / name)
    return work / "config.json"


def _write_config(
    config_path: Path,
    *,
    source_path: Path,
    regular_weight: int,
) -> None:
    base = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    base["nerd_font"]["enable"] = False
    base["cjk"]["variable"] = False
    base["cjk"]["with_nerd_font"] = False
    base["cjk"]["locales"] = {
        "cn": False,
        "jp": False,
        "tc": False,
        "kr": False,
        "custom": [
            {
                "enable": True,
                "locale_name": "Tst",
                "source": {
                    "path": str(source_path),
                    "masters": {
                        "100": {"wght": 100},
                        "400": {"wght": regular_weight},
                        "800": {"wght": 900},
                    },
                },
                "unicode": {
                    "ranges": ["0x4E01"],
                    "exclude_feature_codepoints": False,
                },
            }
        ],
    }
    config_path.write_text(json.dumps(base, indent=2), encoding="utf-8")


class CJKBaseCacheE2ETest(unittest.TestCase):
    def test_master_change_rebuilds_then_reuses_static_font(self) -> None:
        with scratch() as tmp:
            work = Path(tmp)
            config = _setup_workspace(work)
            source = work / "tiny-cjk.ttf"
            write_tiny_cjk_vf(source, light_x=100, regular_x=160, bold_x=260)
            args = ("--debug", "--format", "ttf", "--no-nf", "--no-hinted")
            output = work / "fonts/Tst/MapleMonoDebug-Tst-Regular.ttf"

            _write_config(config, source_path=source, regular_weight=400)
            run_build(work, *args)
            original = _glyph_xmin(output)

            _write_config(config, source_path=source, regular_weight=600)
            run_build(work, *args)
            updated = _glyph_xmin(output)
            self.assertGreater(updated, original)
            self.assertFalse(
                (work / "sources/cjk/tst/.local-base-config.sha256").exists()
            )
            self.assertTrue((work / "fonts/build-cache.json").is_file())

            self.assertIn("Reuse cached tst-static outputs", run_build(work, *args))
            self.assertEqual(_glyph_xmin(output), updated)
