from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Any

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from scripts.cjk.assets import static_base_dir
from scripts.cjk.cache import has_valid_cjk_static_cache, write_static_hash
from scripts.cjk.config import (
    CJKBuildConfig,
    CJKNamingConfig,
    CJKOutputConfig,
    CJKSourceConfig,
)
from scripts.cjk.presets import CJKPresetId, get_preset
from scripts.cjk.resolver import CJKBaseResolver
from scripts.config.base import CJKCommonBuildOptions, ResolvedCJKBuildEntry
from scripts.config.cli import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.config.runtime import BuildRuntimeContext
from scripts.pipeline.nerd_fonts import (
    ensure_font_patcher_available,
)
from scripts.tests.cjk_font_fixtures import build_test_font
from scripts.tests.workflow_fixtures import require_bash
from scripts.utils.errors import BuildDependencyError


def make_runtime_context(tmp_path: Path) -> BuildRuntimeContext:
    return BuildRuntimeContext(
        src_dir="sources",
        output_root=str(tmp_path / "fonts"),
        output_otf=str(tmp_path / "fonts" / "OTF"),
        output_ttf=str(tmp_path / "fonts" / "TTF"),
        output_ttf_hinted=str(tmp_path / "fonts" / "TTF-AutoHint"),
        output_variable=str(tmp_path / "fonts" / "Variable"),
        output_woff2=str(tmp_path / "fonts" / "Woff2"),
        output_nf=str(tmp_path / "fonts" / "NF"),
        ttf_base_dir=str(tmp_path / "fonts" / "TTF-AutoHint"),
        is_nf_built=False,
        is_cjk_built=False,
        effective_github_mirror="github.com",
        font_forge_bin=None,
        resolved_vertical_metric=(1020, -300),
    )


def make_font_config():
    return BuildConfigResolver().load_defaults()


class ProjectConfigResolutionTest(unittest.TestCase):
    def test_project_config_resolves_without_cli_namespace(self) -> None:
        config = BuildConfigResolver().resolve_project_config()

        self.assertEqual(config.family_name, "Maple Mono")
        self.assertEqual(config.formats, ["variable", "ttf", "otf"])

    def test_project_config_loads_the_embedded_font_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text(
                json.dumps({"family_name": "Fixture Mono", "font_version": "8.001"}),
                encoding="utf-8",
            )

            config = BuildConfigResolver(
                project_root=root,
                version_tag="v8.0-beta.1",
            ).resolve_project_config()

            self.assertEqual(config.font_version, "8.001")
            self.assertEqual(config.version_str, "Version 8.001")

    def test_project_config_rejects_an_invalid_embedded_font_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text(
                json.dumps({"font_version": "8.01"}),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "Invalid font_version"):
                BuildConfigResolver(project_root=root).resolve_project_config()


def make_preset(tmp_path: Path, locale_name: str = "CN") -> CJKBuildConfig:
    locale_dir = tmp_path / locale_name.lower()
    return CJKBuildConfig(
        source=CJKSourceConfig(
            path=tmp_path / "source.ttf",
            masters={100: {"wght": 100}, 400: {"wght": 400}, 800: {"wght": 800}},
        ),
        locale_name=locale_name,
        output=CJKOutputConfig(
            dir=locale_dir,
            regular_variable=f"MapleMono-{locale_name}-VF.ttf",
            italic_variable=f"MapleMono-{locale_name}-Italic-VF.ttf",
            static_dir="static",
            static_hash=f"static-{locale_name.lower()}.sha256",
            archive_name=f"{locale_name.lower()}-base-static.zip",
        ),
        naming=CJKNamingConfig(
            family_name=f"Maple Mono {locale_name}",
            postscript_prefix=f"MapleMono{locale_name}",
            static_file_prefix=f"MapleMono{locale_name}",
        ),
    )


def make_entry(
    tmp_path: Path,
    locale_name: str = "CN",
    preset_id: CJKPresetId | None = "cn",
    *,
    clean_cache: bool = False,
) -> ResolvedCJKBuildEntry:
    preset_spec = get_preset(preset_id) if preset_id else None
    return ResolvedCJKBuildEntry(
        entry_id=preset_id or f"custom:{locale_name.lower()}",
        locale_name=locale_name,
        build_config=make_preset(tmp_path, locale_name),
        common_options=CJKCommonBuildOptions(clean_cache=clean_cache),
        is_builtin=bool(preset_id),
        preset_id=preset_id,
        preset_spec=preset_spec,
    )


def write_static_fonts(static_dir: Path, prefix: str, styles: list[str]) -> None:
    static_dir.mkdir(parents=True, exist_ok=True)
    for style in styles:
        write_test_font(static_dir / f"{prefix}-{style}.ttf")


def write_test_font(path: Path) -> None:
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef"])
    builder.setupCharacterMap({})
    builder.setupGlyf({".notdef": TTGlyphPen(None).glyph()})
    builder.setupHorizontalMetrics({".notdef": (600, 0)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable(
        {
            "familyName": "Test",
            "styleName": "Regular",
            "uniqueFontIdentifier": "Test Regular",
            "fullName": "Test Regular",
            "psName": "Test-Regular",
        }
    )
    builder.setupOS2()
    builder.setupPost()
    builder.setupMaxp()
    path.parent.mkdir(parents=True, exist_ok=True)
    builder.save(path)


def write_variable_fonts(config: CJKBuildConfig) -> None:
    write_test_font(config.output.dir / config.output.regular_variable)
    write_test_font(config.output.dir / config.output.italic_variable)


def write_real_variable_fonts(config: CJKBuildConfig) -> tuple[Path, Path]:
    paths = (
        config.output.dir / config.output.regular_variable,
        config.output.dir / config.output.italic_variable,
    )
    for path in paths:
        font = build_test_font(path, variable=True)
        font.close()
    return paths


def resolve_quietly(
    runtime_context: BuildRuntimeContext,
    entry: ResolvedCJKBuildEntry,
    required_styles: list[str],
):
    with redirect_stdout(StringIO()):
        return CJKBaseResolver(runtime_context, make_font_config()).resolve_static_base(
            entry, required_styles
        )


class BuildRuntimeContextCJKStaticBaseTest(unittest.TestCase):
    def test_reuses_valid_local_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            runtime_context = make_runtime_context(tmp_path)
            entry = make_entry(tmp_path)
            static_dir = static_base_dir(entry.build_config)
            write_static_fonts(
                static_dir,
                entry.build_config.naming.static_file_prefix,
                ["Regular"],
            )
            write_static_hash(entry.build_config, static_dir)

            result = resolve_quietly(runtime_context, entry, ["Regular"])

            self.assertEqual(result.source_kind, "local-static")
            self.assertEqual(result.static_dir, static_dir)

    def test_invalid_static_hash_preserves_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            entry = make_entry(tmp_path)
            static_dir = static_base_dir(entry.build_config)
            write_static_fonts(
                static_dir,
                entry.build_config.naming.static_file_prefix,
                ["Regular"],
            )
            write_static_hash(entry.build_config, static_dir)
            entry.build_config.output.dir.joinpath(
                entry.build_config.output.static_hash
            ).write_text("bad-hash", encoding="utf-8")

            self.assertFalse(
                has_valid_cjk_static_cache(
                    entry.build_config,
                    static_dir,
                    {"Regular"},
                )
            )
            self.assertTrue(static_dir.is_dir())
            self.assertEqual(
                entry.build_config.output.dir.joinpath(
                    entry.build_config.output.static_hash
                ).read_text(encoding="utf-8"),
                "bad-hash",
            )


class BuildConfigResolverJsonTest(unittest.TestCase):
    def _resolve_with_config(
        self,
        config_data: dict,
        args: list[str] | None = None,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps(config_data), encoding="utf-8")
            return BuildConfigResolver(project_root=Path(tmp)).resolve(
                parse_args(args or [])
            )

    def test_standard_zero_is_opt_in_and_normal_does_not_enable_it(self) -> None:
        default = self._resolve_with_config({})
        self.assertFalse(default.feature.standard_zero)
        self.assertEqual(default.feature_freeze["zero"], "ignore")

        standard = self._resolve_with_config({}, ["--standard-zero"])
        self.assertTrue(standard.feature.standard_zero)

        configured = self._resolve_with_config({"standard_zero": True})
        self.assertTrue(configured.feature.standard_zero)

        normal = self._resolve_with_config({}, ["--normal"])
        self.assertFalse(normal.feature.standard_zero)
        self.assertEqual(normal.feature_freeze["zero"], "ignore")
        self.assertFalse(normal.to_build_record()["standard_zero"])

    def test_all_top_level_config_sections_resolve_to_runtime_values(self) -> None:
        font_config = self._resolve_with_config(
            {
                "family_name": "Fixture Mono",
                "pool_size": 3,
                "weight_mapping": {"regular": 450},
                "codepoint_alias": {"0xE000": "0x0041"},
                "use_hinted": False,
                "ligature": False,
                "infinite_arrow": True,
                "remove_tag_liga": True,
                "line_height": 1.15,
                "width": "narrow",
                "ttfautohint_param": {"hinting_limit": 180},
                "feature_freeze": {"cv01": "enable"},
                "github_mirror": "mirror.example.com/github.com",
                "nerd_font": {
                    "enable": False,
                    "version": "3.4.0",
                    "mono": True,
                    "propo": False,
                    "variable": True,
                    "use_font_patcher": True,
                    "glyphs": ["--codicons"],
                    "extra_args": ["--careful"],
                },
                "formats": ["otf"],
                "cjk": {
                    "variable": False,
                    "locales": {"jp": True},
                    "with_nerd_font": False,
                    "narrow": True,
                    "scale_factor": [1.1, 0.9],
                },
                "cn": {"enable": True},
            }
        )

        self.assertEqual(font_config.identity.base_family_name, "Fixture Mono")
        self.assertEqual(font_config.pool_size, 3)
        self.assertEqual(font_config.weight_mapping["regular"], 450)
        self.assertEqual(font_config.codepoint_alias, {0xE000: 0x0041})
        self.assertFalse(font_config.use_hinted)
        self.assertFalse(font_config.feature.liga)
        self.assertTrue(font_config.infinite_arrow)
        self.assertTrue(font_config.remove_tag_liga)
        self.assertEqual(font_config.line_height, 1.15)
        self.assertEqual(font_config.width, "narrow")
        self.assertEqual(font_config.ttfautohint_param, {"hinting_limit": 180})
        self.assertEqual(font_config.feature_freeze["cv01"], "enable")
        self.assertEqual(font_config.github_mirror, "mirror.example.com/github.com")
        self.assertFalse(font_config.nerd_font.enable)
        self.assertEqual(font_config.nerd_font.version, "3.4.0")
        self.assertTrue(font_config.nerd_font.mono)
        self.assertFalse(font_config.nerd_font.propo)
        self.assertTrue(font_config.nerd_font.variable)
        self.assertTrue(font_config.nerd_font.use_font_patcher)
        self.assertEqual(font_config.nerd_font.glyphs, ["--codicons"])
        self.assertEqual(font_config.nerd_font.extra_args, ["--careful"])
        self.assertEqual(font_config.formats, ["otf"])
        self.assertEqual(font_config.cjk_output_format, "static")
        self.assertEqual(
            font_config.cjk.locales.builtin_enabled_locales(), ["cn", "jp"]
        )
        self.assertFalse(font_config.cjk.common_options.with_nerd_font)
        self.assertTrue(font_config.cjk.common_options.narrow)
        self.assertEqual(font_config.cjk.common_options.scale_factor, (1.1, 0.9))

    def test_cli_values_override_project_config_across_all_build_sections(self) -> None:
        font_config = self._resolve_with_config(
            {
                "use_hinted": False,
                "ligature": False,
                "line_height": 1.1,
                "width": "narrow",
                "formats": ["otf"],
                "nerd_font": {
                    "enable": False,
                    "mono": False,
                    "propo": False,
                    "variable": False,
                    "use_font_patcher": False,
                },
                "cjk": {
                    "variable": False,
                    "locales": {"cn": False, "jp": False},
                    "narrow": False,
                    "scale_factor": 1.0,
                },
            },
            [
                "--normal",
                "--feat",
                "zero,cv01",
                "--apply-fea-file",
                "--hinted",
                "--liga",
                "--infinite-arrow",
                "--remove-tag-liga",
                "--line-height",
                "1.25",
                "--width",
                "slim",
                "--format",
                "ttf,woff2",
                "--least-styles",
                "--archive",
                "--nf-mono",
                "--nf-propo",
                "--nf-variable",
                "--font-patcher",
                "--cjk",
                "jp",
                "--cjk-variable",
                "--cjk-lang",
                "Latn, Hans",
                "--cjk-hinted",
                "--cjk-both",
            ],
        )

        self.assertTrue(font_config.feature.normal)
        self.assertFalse(font_config.feature.standard_zero)
        self.assertEqual(font_config.feature.feat, ["zero", "cv01"])
        self.assertEqual(font_config.feature_freeze["zero"], "enable")
        self.assertTrue(font_config.apply_fea_file)
        self.assertTrue(font_config.use_hinted)
        self.assertTrue(font_config.feature.liga)
        self.assertTrue(font_config.infinite_arrow)
        self.assertTrue(font_config.remove_tag_liga)
        self.assertEqual(font_config.line_height, 1.25)
        self.assertEqual(font_config.width, "slim")
        self.assertEqual(font_config.formats, ["ttf", "woff2"])
        self.assertTrue(font_config.least_styles)
        self.assertTrue(font_config.cache)
        self.assertTrue(font_config.archive)
        self.assertTrue(font_config.nerd_font.enable)
        self.assertFalse(font_config.nerd_font.mono)
        self.assertTrue(font_config.nerd_font.propo)
        self.assertTrue(font_config.nerd_font.variable)
        self.assertTrue(font_config.nerd_font.use_font_patcher)
        self.assertEqual(font_config.cjk_output_format, "variable")
        self.assertEqual(font_config.cjk.locales.builtin_enabled_locales(), ["jp"])
        self.assertFalse(font_config.cjk.common_options.narrow)
        self.assertEqual(font_config.cjk.common_options.language, "Latn, Hans")
        self.assertEqual(font_config.cjk.common_options.scale_factor, (1.0, 1.0))
        self.assertTrue(font_config.cjk.common_options.use_hinted)
        self.assertTrue(font_config.use_cjk_both)

    def test_cjk_lang_cli_validation_and_cli_only_serialization(self) -> None:
        for invalid in ("", "   ", "Latn, ", "Latn Hans", "中文"):
            with (
                self.subTest(invalid=invalid),
                self.assertRaisesRegex(ValueError, "--cjk-lang"),
            ):
                self._resolve_with_config({}, ["--cjk", "cn", "--cjk-lang", invalid])

        default_config = self._resolve_with_config({}, ["--cjk", "cn"])
        self.assertIsNone(default_config.cjk.common_options.language)
        self.assertNotIn("language", default_config.cjk.to_dict())
        self.assertNotIn("language", default_config.to_build_record()["cjk"])

        overridden = self._resolve_with_config(
            {}, ["--cjk", "cn", "--cjk-lang", "zh-Hans, Latn"]
        )
        self.assertEqual(overridden.cjk.common_options.language, "zh-Hans, Latn")
        self.assertEqual(overridden.cjk.to_dict()["language"], "zh-Hans, Latn")

    def test_schema_constrained_config_values_are_rejected_during_resolution(
        self,
    ) -> None:
        cases = (
            ({"width": "wide"}, "width"),
            ({"feature_freeze": {"cv01": "sometimes"}}, "cv01"),
            ({"nerd_font": {"glyphs": "--complete"}}, "nerd_font.glyphs"),
            ({"nerd_font": {"extra_args": "--careful"}}, "nerd_font.extra_args"),
        )
        for config_data, field in cases:
            with self.subTest(field=field):
                with self.assertRaises(ValueError) as error:
                    self._resolve_with_config(config_data)

                self.assertIn(field, str(error.exception))

    def test_variable_nerd_font_rejects_static_cjk_output(self) -> None:
        with self.assertRaisesRegex(ValueError, "cjk.variable=true"):
            self._resolve_with_config(
                {
                    "nerd_font": {"enable": True, "variable": True},
                    "cjk": {"locales": {"jp": True}},
                }
            )

    def test_variable_nerd_font_allows_variable_cjk_output(self) -> None:
        config = self._resolve_with_config(
            {
                "nerd_font": {"enable": True, "variable": True},
                "cjk": {
                    "variable": True,
                    "locales": {"jp": True},
                },
            }
        )
        self.assertTrue(config.nerd_font.variable)
        self.assertEqual(config.cjk_output_format, "variable")

    def test_googlefonts_overrides_json_outputs_preserving_customizations(
        self,
    ) -> None:
        config = self._resolve_with_config(
            {
                "formats": ["ttf", "ttf-autohint", "woff2"],
                "use_hinted": True,
                "standard_zero": True,
                "line_height": 1.1,
                "width": "narrow",
                "feature_freeze": {"cv01": "enable"},
                "nerd_font": {"enable": True},
                "cjk": {"locales": {"cn": True}},
            },
            ["--googlefonts", "--qa", "--normal"],
        )
        self.assertTrue(config.googlefonts)
        self.assertTrue(config.qa)
        self.assertEqual(config.formats, ["variable", "ttf", "otf"])
        self.assertFalse(config.nerd_font.enable)
        self.assertFalse(config.use_hinted)
        self.assertEqual(config.get_selected_cjk_entries(), [])
        self.assertTrue(config.feature.normal)
        self.assertTrue(config.feature.standard_zero)
        self.assertEqual(config.line_height, 1.1)
        self.assertEqual(config.width, "narrow")
        self.assertEqual(config.feature_freeze["cv01"], "enable")

    def test_rejects_non_object_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.json"
            config_path.write_text("[]", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "JSON object"):
                BuildConfigResolver(project_root=Path(tmp)).resolve(parse_args([]))

    def test_feature_boolean_rejects_non_boolean_values(self) -> None:
        for field in ("use_hinted", "standard_zero"):
            for value in ("false", "true", 0, 1, None):
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(ValueError) as error,
                ):
                    self._resolve_with_config({field: value})

                self.assertIn(field, str(error.exception))

    def test_json_boolean_fields_report_their_full_paths(self) -> None:
        common_options = (
            "with_nerd_font",
            "fix_meta_table",
            "clean_cache",
            "narrow",
            "use_hinted",
        )
        cases: list[tuple[dict[str, Any], str]] = [
            ({"ligature": None}, "ligature"),
            ({"remove_tag_liga": 0}, "remove_tag_liga"),
            ({"nerd_font": {"enable": "false"}}, "nerd_font.enable"),
            ({"nerd_font": {"mono": 1}}, "nerd_font.mono"),
            ({"nerd_font": {"propo": None}}, "nerd_font.propo"),
            ({"nerd_font": {"variable": "true"}}, "nerd_font.variable"),
            (
                {"nerd_font": {"use_font_patcher": "true"}},
                "nerd_font.use_font_patcher",
            ),
            ({"cjk": {"locales": {"cn": "false"}}}, "cjk.locales.cn"),
            (
                {"cjk": {"locales": {"custom": [{"enable": 1}]}}},
                "cjk.locales.custom[0].enable",
            ),
        ]
        cases.extend(({"cjk": {key: "false"}}, f"cjk.{key}") for key in common_options)
        cases.append(({"cn": {"enable": None}}, "cn.enable"))
        cases.extend(({"cn": {key: "true"}}, f"cn.{key}") for key in common_options)

        for config_data, field in cases:
            with self.subTest(field=field), self.assertRaises(ValueError) as error:
                self._resolve_with_config(config_data)

            self.assertIn(field, str(error.exception))

    def test_real_booleans_remain_supported(self) -> None:
        font_config = self._resolve_with_config(
            {
                "use_hinted": False,
                "standard_zero": True,
                "ligature": True,
                "remove_tag_liga": True,
                "nerd_font": {
                    "enable": True,
                    "mono": False,
                    "propo": True,
                    "use_font_patcher": False,
                },
                "cjk": {
                    "locales": {"cn": False, "jp": True},
                    "with_nerd_font": True,
                    "fix_meta_table": False,
                    "clean_cache": True,
                    "narrow": False,
                    "use_hinted": True,
                },
            }
        )

        self.assertFalse(font_config.feature.hinted)
        self.assertTrue(font_config.feature.standard_zero)
        self.assertTrue(font_config.feature.liga)
        self.assertTrue(font_config.feature.remove_tag_liga)
        self.assertTrue(font_config.nerd_font.enable)
        self.assertFalse(font_config.nerd_font.mono)
        self.assertTrue(font_config.nerd_font.propo)
        self.assertFalse(font_config.nerd_font.use_font_patcher)
        self.assertEqual(font_config.cjk.locales.builtin_enabled_locales(), ["jp"])
        self.assertEqual(
            font_config.cjk.common_options,
            CJKCommonBuildOptions(
                with_nerd_font=True,
                fix_meta_table=False,
                clean_cache=True,
                narrow=False,
                use_hinted=True,
            ),
        )

    def test_false_legacy_cn_enable_preserves_cjk_locale_selection(self) -> None:
        font_config = self._resolve_with_config(
            {
                "cjk": {"locales": {"cn": True}},
                "cn": {"enable": False},
            }
        )

        self.assertEqual(font_config.cjk.locales.builtin_enabled_locales(), ["cn"])

    def test_infinite_arrow_accepts_boolean(self) -> None:
        for value in (True, False):
            with self.subTest(value=value):
                font_config = self._resolve_with_config({"infinite_arrow": value})

            self.assertIs(font_config.feature.infinite_arrow, value)

    def test_infinite_arrow_defaults_to_true(self) -> None:
        font_config = self._resolve_with_config({})

        self.assertTrue(font_config.infinite_arrow)
        self.assertTrue(font_config.to_build_record()["infinite_arrow"])

    def test_infinite_arrow_schema_is_boolean_and_defaults_to_true(self) -> None:
        schema = json.loads(Path("sources/schema.json").read_text(encoding="utf-8"))
        infinite_arrow = schema["properties"]["infinite_arrow"]

        self.assertEqual(infinite_arrow["type"], "boolean")
        self.assertTrue(infinite_arrow["default"])

    def test_infinite_arrow_cli_overrides_config(self) -> None:
        disabled = self._resolve_with_config(
            {"infinite_arrow": True},
            ["--no-infinite-arrow"],
        )
        enabled = self._resolve_with_config(
            {"infinite_arrow": False},
            ["--infinite-arrow"],
        )

        self.assertFalse(disabled.infinite_arrow)
        self.assertTrue(enabled.infinite_arrow)

    def test_infinite_arrow_rejects_null_strings_and_integers(self) -> None:
        for value in (None, "false", "true", 0, 1):
            with self.subTest(value=value), self.assertRaises(ValueError) as error:
                self._resolve_with_config({"infinite_arrow": value})

            self.assertIn("infinite_arrow", str(error.exception))

    def test_cjk_scale_punctuation_factor_defaults_to_none_and_matches_schema(
        self,
    ) -> None:
        font_config = self._resolve_with_config({})
        schema = json.loads(Path("sources/schema.json").read_text(encoding="utf-8"))
        prop = schema["definitions"]["cjk_common_config"]["properties"][
            "scale_punctuation_factor"
        ]

        self.assertIsNone(font_config.cjk.common_options.scale_punctuation_factor)
        self.assertIsNone(font_config.cjk.to_dict()["scale_punctuation_factor"])
        self.assertEqual(prop["type"], ["number", "array", "null"])
        self.assertIsNone(prop["default"])

    def test_cjk_scale_punctuation_factor_resolves_from_config_and_cli(self) -> None:
        from_config = self._resolve_with_config(
            {
                "cjk": {
                    "scale_factor": 1.15,
                    "scale_punctuation_factor": [1.0, 0.95],
                }
            }
        )
        self.assertEqual(from_config.cjk.common_options.scale_factor, (1.15, 1.15))
        self.assertEqual(
            from_config.cjk.common_options.scale_punctuation_factor, (1.0, 0.95)
        )
        self.assertEqual(
            from_config.cjk.to_dict()["scale_punctuation_factor"], [1.0, 0.95]
        )

        overridden = self._resolve_with_config(
            {
                "cjk": {
                    "scale_factor": 1.15,
                    "scale_punctuation_factor": [1.0, 0.95],
                }
            },
            ["--cjk-scale-punctuation-factor", "1.0"],
        )
        self.assertEqual(
            overridden.cjk.common_options.scale_punctuation_factor, (1.0, 1.0)
        )

        explicit_null = self._resolve_with_config(
            {"cjk": {"scale_factor": 1.15, "scale_punctuation_factor": None}}
        )
        self.assertIsNone(explicit_null.cjk.common_options.scale_punctuation_factor)


class BuildConfigResolverCJKEntryTest(unittest.TestCase):
    def _resolve_with_config(
        self,
        config_data: dict,
        args: list[str] | None = None,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "config.json").write_text(
                json.dumps(config_data),
                encoding="utf-8",
            )
            resolver = BuildConfigResolver(project_root=tmp_path)
            return resolver.resolve(parse_args(args or []))

    def test_builtin_locale_booleans_resolve_to_entries(self) -> None:
        font_config = self._resolve_with_config(
            {
                "cjk": {
                    "locales": {
                        "cn": True,
                        "jp": False,
                        "tc": True,
                        "kr": False,
                        "custom": [],
                    }
                }
            }
        )

        self.assertEqual(
            [entry.entry_id for entry in font_config.get_selected_cjk_entries()],
            ["cn", "tc"],
        )

    def test_cjk_variable_resolves_from_project_config(self) -> None:
        font_config = self._resolve_with_config(
            {
                "cjk": {
                    "variable": True,
                    "locales": {},
                }
            }
        )

        self.assertEqual(font_config.cjk_output_format, "variable")

    def test_cjk_variable_cli_override_takes_precedence(self) -> None:
        font_config = self._resolve_with_config(
            {
                "cjk": {
                    "variable": False,
                    "locales": {},
                }
            },
            ["--cjk-variable"],
        )

        self.assertEqual(font_config.cjk_output_format, "variable")

    def test_rejects_non_boolean_cjk_variable(self) -> None:
        with self.assertRaisesRegex(ValueError, "cjk.variable must be a boolean"):
            self._resolve_with_config(
                {
                    "cjk": {
                        "variable": "yes",
                        "locales": {},
                    }
                }
            )

    def test_custom_enable_controls_resolved_entries(self) -> None:
        font_config = self._resolve_with_config(
            {
                "cjk": {
                    "locales": {
                        "cn": False,
                        "jp": False,
                        "tc": False,
                        "kr": False,
                        "custom": [
                            {
                                "enable": True,
                                "locale_name": "HK",
                                "source": {
                                    "path": "hk.ttf",
                                    "masters": {
                                        "100": {"wght": 100},
                                        "400": {"wght": 400},
                                        "800": {"wght": 800},
                                    },
                                },
                            },
                            {
                                "enable": False,
                                "locale_name": "MO",
                                "source": {
                                    "path": "mo.ttf",
                                    "masters": {
                                        "100": {"wght": 100},
                                        "400": {"wght": 400},
                                        "800": {"wght": 800},
                                    },
                                },
                            },
                        ],
                    }
                }
            }
        )

        entries = font_config.get_selected_cjk_entries()
        self.assertEqual([entry.entry_id for entry in entries], ["custom:hk"])
        self.assertEqual(entries[0].locale_name, "HK")

    def test_cjk_cli_only_enables_builtin_entries(self) -> None:
        font_config = self._resolve_with_config(
            {
                "cjk": {
                    "locales": {
                        "cn": False,
                        "jp": False,
                        "tc": False,
                        "kr": False,
                        "custom": [
                            {
                                "enable": True,
                                "locale_name": "HK",
                                "source": {
                                    "path": "hk.ttf",
                                    "masters": {
                                        "100": {"wght": 100},
                                        "400": {"wght": 400},
                                        "800": {"wght": 800},
                                    },
                                },
                            }
                        ],
                    }
                }
            },
            ["--cjk", "jp"],
        )

        self.assertEqual(
            [entry.entry_id for entry in font_config.get_selected_cjk_entries()],
            ["jp", "custom:hk"],
        )


class BuildConfigResolverCodepointAliasTest(unittest.TestCase):
    def _resolve(self, codepoint_alias):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text(
                json.dumps({"codepoint_alias": codepoint_alias}),
                encoding="utf-8",
            )
            return BuildConfigResolver(project_root=root).resolve(parse_args([]))

    def test_resolves_and_serializes_extra_codepoint_aliases(self) -> None:
        font_config = self._resolve({"0xE000": "0x004B"})

        self.assertEqual(font_config.codepoint_alias, {0xE000: 0x004B})
        self.assertEqual(
            font_config.to_dict()["metrics"]["codepoint_alias"],
            {"0xE000": "0x004B"},
        )
        self.assertEqual(
            font_config.to_build_record()["codepoint_alias"],
            {"0xE000": "0x004B"},
        )

    def test_empty_mapping_adds_no_extra_aliases(self) -> None:
        self.assertEqual(self._resolve({}).codepoint_alias, {})

    def test_rejects_invalid_unicode_scalars(self) -> None:
        for mapping in (
            {"2126": "0x03A9"},
            {"0x110000": "0x004B"},
            {"0xE000": "0xD800"},
            {"0xE000": "0xE000"},
        ):
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                self._resolve(mapping)

    def test_resolves_configured_compatibility_alias(self) -> None:
        font_config = self._resolve({"0x212A": "0x0041"})

        self.assertEqual(font_config.codepoint_alias, {0x212A: 0x0041})
        self.assertEqual(
            font_config.to_dict()["metrics"]["codepoint_alias"],
            {"0x212A": "0x0041"},
        )


class NerdFontDependencyTest(unittest.TestCase):
    def test_uses_font_patcher_is_pure_decision(self) -> None:
        font_config = make_font_config()

        self.assertFalse(font_config.nerd_font.uses_font_patcher())

        font_config.nerd_font.use_font_patcher = True
        self.assertTrue(font_config.nerd_font.uses_font_patcher())

    def test_ensure_font_patcher_available_raises_for_missing_fontforge(self) -> None:
        runtime_context = make_runtime_context(Path("."))
        font_config = make_font_config()
        font_config.nerd_font.use_font_patcher = True

        with self.assertRaisesRegex(BuildDependencyError, "FontForge bin"):
            ensure_font_patcher_available(font_config, runtime_context)

    def test_needs_font_patcher_for_args_matches_effective_nerd_font_resolution(
        self,
    ) -> None:
        import json

        from scripts.pipeline.nerd_fonts import needs_font_patcher_for_args

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def make_project(name: str, data: dict[str, object]) -> Path:
                proj = root / name
                proj.mkdir()
                (proj / "config.json").write_text(json.dumps(data), encoding="utf-8")
                return proj

            default_proj = make_project("default", {})
            custom_glyphs_proj = make_project(
                "glyphs", {"nerd_font": {"glyphs": ["--fontawesome"]}}
            )
            extra_args_proj = make_project(
                "extra", {"nerd_font": {"extra_args": ["--careful"]}}
            )
            explicit_proj = make_project(
                "explicit", {"nerd_font": {"use_font_patcher": True}}
            )

            # Default config with --nf uses prebuilt base (no FontForge needed).
            self.assertFalse(
                needs_font_patcher_for_args(["--nf"], project_root=default_proj)
            )
            # Explicit --font-patcher with --nf requires FontForge.
            self.assertTrue(
                needs_font_patcher_for_args(
                    ["--nf", "--font-patcher"], project_root=default_proj
                )
            )
            # Custom glyphs / extra_args / config use_font_patcher require FontForge when NF enabled.
            for proj in (custom_glyphs_proj, extra_args_proj, explicit_proj):
                with self.subTest(config=proj.name):
                    self.assertTrue(
                        needs_font_patcher_for_args(["--nf"], project_root=proj)
                    )
                    # --no-nf disables Nerd Font entirely, even with --font-patcher or custom config.
                    self.assertFalse(
                        needs_font_patcher_for_args(
                            ["--no-nf", "--font-patcher"], project_root=proj
                        )
                    )
                    self.assertFalse(
                        needs_font_patcher_for_args(
                            ["--nf-mono", "--no-nf", "--font-patcher"],
                            project_root=proj,
                        )
                    )

    def test_custom_workflow_preserves_archives_and_explicit_format_selection(
        self,
    ) -> None:
        import yaml

        bash = require_bash()
        workflow = yaml.safe_load(
            Path(".github/workflows/custom.yml").read_text(encoding="utf-8")
        )
        steps = workflow["jobs"]["custom-build"]["steps"]
        install_step = next(s for s in steps if s.get("name") == "Install dependencies")
        build_step = next(s for s in steps if s.get("id") == "build")
        python = shlex.quote(sys.executable)
        default_formats = ["variable", "ttf", "ttf-autohint", "otf", "woff2"]
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                **os.environ,
                "RUNNER_TEMP": tmp,
                "INCLUDE_CN": "false",
                "NORMAL": "false",
                "NO_LIGA": "false",
                "WIDTH": "default",
                "NERD_FONT": "default",
                "FEATURES": "cv01, cv02",
                "GITHUB_ACTIONS": "1",
            }
            for extra, no_hinted, formats, use_nf in (
                ("", "false", default_formats, True),
                ("", "true", default_formats, True),
                ("--format woff2", "false", ["woff2"], True),
                ("--format=variable", "false", ["variable"], True),
                ("--ttf-only", "false", ["ttf"], True),
                ("--googlefonts", "true", ["variable", "ttf", "otf"], False),
            ):
                with self.subTest(extra=extra, no_hinted=no_hinted):
                    result = subprocess.run(
                        [
                            bash,
                            "-e",
                            "-c",
                            "pip() { :; }; sudo() { return 1; }\n"
                            f'python() {{ {python} "$@"; }}\n'
                            + install_step["run"]
                            + f'\npython() {{ {python} "$@" --dry; }}\n'
                            + build_step["run"],
                        ],
                        env={
                            **env,
                            "EXTRA_BUILD_ARGS": extra,
                            "NO_HINTED": no_hinted,
                        },
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    config = json.loads(result.stdout)
                    self.assertTrue(config["behavior"]["archive"])
                    self.assertEqual(config["behavior"]["formats"], formats)
                    self.assertEqual(config["nerd_font"]["enable"], use_nf)
                    self.assertEqual(config["feature"]["hinted"], no_hinted == "false")
                    self.assertEqual(config["feature"]["feat"], ["cv01", "cv02"])

    def test_resolver_rejects_narrowed_width_exceeding_build_cjk_width(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config_data = {
                "cjk": {
                    "locales": {
                        "custom": [
                            {
                                "locale_name": "HK",
                                "transform": {"target_advance_width": 1400},
                                "narrowed_glyph_width_config": [
                                    {"width": 1300, "ranges": ["0xAC00"]}
                                ],
                                "source": {
                                    "path": "sources/cjk/variable-source/Source.ttf",
                                    "masters": {
                                        "100": {"wght": 200},
                                        "400": {"wght": 400},
                                        "800": {"wght": 800},
                                    },
                                },
                            }
                        ]
                    }
                }
            }
            (root / "config.json").write_text(json.dumps(config_data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "1200"):
                BuildConfigResolver(project_root=root).resolve_project_config()

    def test_font_patcher_implicitly_enables_nerd_font_unless_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resolver = BuildConfigResolver(project_root=root, version_tag="v7.9")
            enabled_cfg = resolver.resolve(
                parse_args(["--font-patcher"], version="v7.9")
            )
            self.assertTrue(enabled_cfg.nerd_font.enable)
            self.assertTrue(enabled_cfg.nerd_font.use_font_patcher)

            disabled_cfg = resolver.resolve(
                parse_args(["--font-patcher", "--no-nf"], version="v7.9")
            )
            self.assertFalse(disabled_cfg.nerd_font.enable)
            self.assertTrue(disabled_cfg.nerd_font.use_font_patcher)

    def test_empty_build_formats_raises_value_error(self) -> None:
        from scripts.config.normalize import normalize_build_formats

        for empty in ("", ",", []):
            with self.assertRaisesRegex(ValueError, "At least one build format"):
                normalize_build_formats(empty)


if __name__ == "__main__":
    unittest.main()
