from __future__ import annotations

import unittest
from pathlib import Path

from scripts.cjk.presets import build_preset_config, get_preset
from scripts.config.base import (
    CJKCommonBuildOptions,
    FeatureBuildConfig,
    NerdFontBuildConfig,
    ResolvedCJKBuildEntry,
    ResolvedConfig,
)
from scripts.pipeline.format.cjk.variable import CJKVariable
from scripts.pipeline.format.nerd_font import requires_font_patcher
from scripts.pipeline.format.nerd_font.source import (
    asset_inputs,
    build_nf_by_prebuild_nerd_font,
)
from scripts.pipeline.format.nerd_font.variable import NerdFontVariable


def _make_cfg(
    *,
    width: str = "default",
    nf_enable: bool = True,
    nf_variable: bool = False,
) -> ResolvedConfig:
    return ResolvedConfig(
        feature=FeatureBuildConfig(width=width),
        nerd_font=NerdFontBuildConfig(enable=nf_enable, variable=nf_variable),
    )


def _make_cjk_entry() -> ResolvedCJKBuildEntry:
    preset_config = build_preset_config("cn")
    return ResolvedCJKBuildEntry(
        entry_id="cn",
        locale_name=preset_config.locale_name,
        build_config=preset_config,
        common_options=CJKCommonBuildOptions(),
        is_builtin=True,
        preset_spec=get_preset("cn"),
    )


class TestNonDefaultWidthUsesFontPatcher(unittest.TestCase):
    def test_resolved_config_and_requirements(self) -> None:
        default_cfg = _make_cfg(width="default", nf_variable=True)
        self.assertFalse(default_cfg.uses_font_patcher())
        self.assertFalse(requires_font_patcher(default_cfg))
        self.assertFalse(default_cfg.needs_nerd_font_static_base())
        self.assertFalse(default_cfg.needs_hinted_ttf())

        for width in ("narrow", "slim"):
            cfg = _make_cfg(width=width, nf_variable=True)
            self.assertTrue(cfg.uses_font_patcher())
            self.assertTrue(requires_font_patcher(cfg))
            self.assertTrue(cfg.needs_nerd_font_static_base())
            self.assertTrue(cfg.needs_hinted_ttf())

        disabled_cfg = _make_cfg(width="narrow", nf_enable=False)
        self.assertTrue(disabled_cfg.uses_font_patcher())
        self.assertFalse(requires_font_patcher(disabled_cfg))

    def test_asset_inputs_and_prebuilt_guard(self) -> None:
        default_cfg = _make_cfg(width="default")
        self.assertEqual(asset_inputs(default_cfg)[0].name, "MapleMono-NF-Base.ttf")

        narrow_cfg = _make_cfg(width="narrow")
        self.assertEqual(asset_inputs(narrow_cfg), [Path("FontPatcher")])
        with self.assertRaises(ValueError):
            build_nf_by_prebuild_nerd_font(Path("dummy.ttf"), narrow_cfg)

    def test_variable_output_dependencies(self) -> None:
        default_cfg = _make_cfg(width="default", nf_variable=True)
        narrow_cfg = _make_cfg(width="narrow", nf_variable=True)
        self.assertEqual(NerdFontVariable(default_cfg).deps(), ("variable",))
        self.assertEqual(
            NerdFontVariable(narrow_cfg).deps(), ("variable", "ttf-autohint")
        )

        entry = _make_cjk_entry()
        cjk_default = CJKVariable(
            _make_cfg(width="default", nf_variable=False), entry, "NF-CN", nf=True
        )
        cjk_narrow = CJKVariable(
            _make_cfg(width="narrow", nf_variable=False), entry, "NF-CN", nf=True
        )
        self.assertEqual(cjk_default.deps(), ("variable",))
        self.assertEqual(cjk_narrow.deps(), ("variable", "nf"))


if __name__ == "__main__":
    unittest.main()
