import contextlib
import io
import json
import unittest
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from unittest.mock import patch

from scripts.config.cli.args import build_parser, parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.pipeline.command import run_command
from scripts.tests.helpers import resolve, scratch
from scripts.utils.logging import logger
from scripts.utils.version import version_tag


def resolve_with_config(config: Mapping[str, object], *args: str):
    """Resolve CLI arguments on top of a temporary config.json."""
    with scratch() as tmp:
        Path(tmp, "config.json").write_text(json.dumps(config))
        resolver = BuildConfigResolver(tmp, version_tag=version_tag())
        return resolver.resolve(parse_args(list(args), version=version_tag()))


def never_called(_cfg) -> None:
    raise AssertionError("an invalid configuration must not build")


def usage_error(*args: str) -> str:
    """The message argparse prints for invalid arguments."""
    error = io.StringIO()
    with (
        contextlib.redirect_stderr(error),
        contextlib.suppress(SystemExit),
    ):
        parse_args(list(args))
    return error.getvalue()


class DebugBuildTest(unittest.TestCase):
    def test_debug_skips_nerd_font_even_when_requested(self) -> None:
        for flags in (
            ["--nf"],
            ["--nf-mono"],
            ["--nf-propo"],
            ["--nf-variable"],
            ["--font-patcher"],
        ):
            with self.subTest(flags=flags):
                with self.assertLogs(logger, "WARNING"):
                    cfg = resolve("--debug", "--format", "ttf", *flags)
                self.assertFalse(cfg.nerd_font.enable)

    def test_debug_skips_nerd_font_from_config_json(self) -> None:
        cfg = resolve_with_config({"nerd_font": {"enable": True}}, "--debug")
        self.assertFalse(cfg.nerd_font.enable)

    def test_nerd_font_still_builds_without_debug(self) -> None:
        self.assertTrue(resolve("--format", "ttf", "--nf").nerd_font.enable)

    def test_debug_with_only_otf_or_woff2_is_an_error(self) -> None:
        for formats in ("otf", "woff2", "otf,woff2"):
            with (
                self.subTest(formats=formats),
                self.assertRaisesRegex(ValueError, "--debug skips"),
            ):
                resolve("--debug", "--format", formats)

    def test_debug_keeps_other_requested_formats(self) -> None:
        cfg = resolve("--debug", "--format", "otf,ttf")
        self.assertEqual(cfg.formats, ["otf", "ttf"])


class FeatureNameTest(unittest.TestCase):
    def test_known_names_are_accepted(self) -> None:
        cfg = resolve("--feat", "zero,cv01,ss07,cv95")
        self.assertEqual(cfg.feature_freeze["ss07"], "enable")

    def test_wrong_case_suggests_the_lowercase_name(self) -> None:
        for name, suggestion in (("ZERO", "zero"), ("Ss01", "ss01")):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(
                    ValueError, rf"Unknown feature '{name}' in --feat.*'{suggestion}'"
                ),
            ):
                resolve("--feat", name)

    def test_unknown_names_are_rejected(self) -> None:
        for name in ("foo", "cv99999", "calt"):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, f"Unknown feature '{name}'"),
            ):
                resolve("--feat", f"zero,{name}")

    def test_config_json_feature_freeze_rejects_unknown_keys(self) -> None:
        with self.assertRaisesRegex(
            ValueError, "Unknown feature 'zzz' in feature_freeze"
        ):
            resolve_with_config({"feature_freeze": {"zzz": "enable"}})
        with self.assertRaisesRegex(ValueError, "did you mean 'ss01'"):
            resolve_with_config({"feature_freeze": {"SS01": "enable"}})
        cfg = resolve_with_config({"feature_freeze": {"ss01": "enable"}})
        self.assertEqual(cfg.feature_freeze["ss01"], "enable")

    def test_disable_feat_overrides_normal_feat_and_config_json(self) -> None:
        cfg = resolve_with_config(
            {"feature_freeze": {"ss01": "enable"}},
            "--normal",
            "--feat",
            "zero,cv01",
            "--disable-feat",
            "cv01,cv35,ss01",
        )
        self.assertEqual(cfg.family_name, "Maple Mono Normal")
        self.assertEqual(cfg.feature.disable_feat, ["cv01", "cv35", "ss01"])
        self.assertEqual(cfg.feature_freeze["cv01"], "disable")
        self.assertEqual(cfg.feature_freeze["cv35"], "disable")
        self.assertEqual(cfg.feature_freeze["ss01"], "disable")
        self.assertEqual(cfg.feature_freeze["zero"], "enable")
        self.assertEqual(cfg.feature_freeze["cv02"], "enable")
        self.assertNotIn("cv01", cfg.feature.normal_implied)
        self.assertNotIn("cv35", cfg.feature.normal_implied)

    def test_disable_feat_rejects_wrong_case_and_unknown_names(self) -> None:
        with self.assertRaisesRegex(
            ValueError, r"Unknown feature 'CV01' in --disable-feat.*'cv01'"
        ):
            resolve("--disable-feat", "CV01")
        for name in ("foo", "calt"):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(
                    ValueError, rf"Unknown feature '{name}' in --disable-feat"
                ),
            ):
                resolve("--disable-feat", f"cv01,{name}")


class NegativeFlagTest(unittest.TestCase):
    def test_negative_flags_override_config_json(self) -> None:
        config = {
            "standard_zero": True,
            "remove_tag_liga": True,
            "legacy_thin_weight_class": True,
            "nerd_font": {
                "enable": True,
                "mono": True,
                "variable": True,
                "use_font_patcher": True,
            },
            "cjk": {"variable": True},
        }
        cfg = resolve_with_config(
            config,
            "--no-standard-zero",
            "--no-remove-tag-liga",
            "--no-legacy-thin-weight-class",
            "--no-nf-mono",
            "--no-nf-variable",
            "--no-font-patcher",
            "--no-cjk-variable",
        )
        self.assertFalse(cfg.feature.standard_zero)
        self.assertFalse(cfg.feature.remove_tag_liga)
        self.assertFalse(cfg.feature.legacy_thin_weight_class)
        self.assertFalse(cfg.nerd_font.mono)
        self.assertFalse(cfg.nerd_font.variable)
        self.assertFalse(cfg.nerd_font.use_font_patcher)
        self.assertEqual(cfg.cjk_output_format, "static")
        # Negative flags never switch Nerd Font on.
        self.assertTrue(cfg.nerd_font.enable)

    def test_no_nf_propo_and_no_cjk_narrow(self) -> None:
        cfg = resolve_with_config(
            {"nerd_font": {"propo": True}, "cjk": {"narrow": True}},
            "--no-nf-propo",
            "--no-cjk-narrow",
        )
        self.assertFalse(cfg.nerd_font.propo)
        self.assertFalse(cfg.cjk.common_options.narrow)

    def test_positive_flags_still_work(self) -> None:
        cfg = resolve(
            "--standard-zero",
            "--remove-tag-liga",
            "--legacy-thin-weight-class",
            "--nf-mono",
            "--nf-variable",
            "--font-patcher",
        )
        self.assertTrue(cfg.feature.standard_zero)
        self.assertTrue(cfg.feature.remove_tag_liga)
        self.assertTrue(cfg.feature.legacy_thin_weight_class)
        self.assertTrue(cfg.nerd_font.enable)
        self.assertTrue(cfg.nerd_font.mono)
        self.assertTrue(cfg.nerd_font.variable)
        self.assertTrue(cfg.nerd_font.use_font_patcher)

    def test_flags_without_negative_use_config_json(self) -> None:
        cfg = resolve_with_config({"standard_zero": True})
        self.assertTrue(cfg.feature.standard_zero)

    def test_positive_and_negative_forms_are_mutually_exclusive(self) -> None:
        for name in (
            "standard-zero",
            "remove-tag-liga",
            "legacy-thin-weight-class",
            "nf-mono",
            "nf-propo",
            "nf-variable",
            "font-patcher",
            "cjk-narrow",
            "cjk-variable",
        ):
            with self.subTest(name=name):
                self.assertIn(
                    "not allowed with argument",
                    usage_error(f"--{name}", f"--no-{name}"),
                )

    def test_every_negative_flag_is_documented(self) -> None:
        reference = Path("documentation/cli.md").read_text(encoding="utf-8")
        for action in build_parser()._actions:
            for option in action.option_strings:
                if option.startswith("--no-"):
                    self.assertIn(option, reference)


class ValidationErrorTest(unittest.TestCase):
    def assert_friendly_error(self, *args: str) -> str:
        with (
            self.assertLogs(logger, "ERROR") as logs,
            self.assertRaises(SystemExit) as raised,
        ):
            run_command(never_called, list(args))
        self.assertEqual(raised.exception.code, 2)
        return "\n".join(logs.output)

    def test_invalid_values_exit_without_a_traceback(self) -> None:
        for args in (
            ["--line-height", "0"],
            ["--line-height", "-1"],
            ["--line-height", "nan"],
            ["--line-height", "inf"],
            ["--cjk", "xx"],
            ["--nf-variable", "--cjk", "cn"],
            ["--cjk-variable", "--cjk", "cn", "--cjk-narrow"],
            ["--qa", "--format", "ttf"],
            ["--debug", "--format", "otf"],
            ["--feat", "ZERO"],
            ["--disable-feat", "ZERO"],
        ):
            with self.subTest(args=args):
                output = self.assert_friendly_error(*args)
                self.assertIn("Invalid configuration:", output)
                self.assertNotIn("Traceback", output)

    def test_malformed_config_json_scale_factors_exit_without_a_traceback(
        self,
    ) -> None:
        for field, value in (
            ("scale_factor", [1]),
            ("scale_factor", [1, None]),
            ("scale_factor", [1, 2, 3]),
            ("scale_factor", "abc"),
            ("scale_punctuation_factor", [1]),
        ):
            with self.subTest(field=field, value=value), scratch() as tmp:
                Path(tmp, "config.json").write_text(
                    json.dumps({"cjk": {"locales": ["cn"], field: value}})
                )
                with patch(
                    "scripts.pipeline.command.BuildConfigResolver",
                    partial(BuildConfigResolver, tmp),
                ):
                    output = self.assert_friendly_error("--dry")
                self.assertIn(f"cjk.{field} must be", output)
                self.assertNotIn("Traceback", output)

    def test_dry_run_reports_invalid_values_too(self) -> None:
        self.assert_friendly_error("--dry", "--line-height", "nan")

    def test_argparse_messages_do_not_expose_helper_names(self) -> None:
        for args in (
            ["--format", "foo"],
            ["--cjk-scale-factor", "abc"],
            ["--cn-scale-factor", "abc"],
        ):
            with self.subTest(args=args):
                message = usage_error(*args)
                self.assertNotIn("normalize_build_formats", message)
                self.assertNotIn("parse_scale_factor", message)
                self.assertNotIn("_scale_factor", message)
                self.assertNotIn("_build_formats", message)
        self.assertIn("Unsupported build format: foo", usage_error("--format", "foo"))
        self.assertIn(
            "invalid scale factor 'abc'", usage_error("--cjk-scale-factor", "abc")
        )


class DeprecatedAliasTest(unittest.TestCase):
    def test_ttf_only_conflicts_with_a_different_format(self) -> None:
        with self.assertRaisesRegex(
            ValueError, "--ttf-only conflicts with --format otf"
        ):
            resolve("--ttf-only", "--format", "otf")

    def test_ttf_only_matches_format_ttf_and_overrides_config_json(self) -> None:
        with self.assertLogs(logger, "WARNING"):
            self.assertEqual(resolve("--ttf-only").formats, ["ttf"])
        with self.assertLogs(logger, "WARNING"):
            self.assertEqual(resolve("--ttf-only", "--format", "ttf").formats, ["ttf"])

    def test_cn_scale_factor_conflicts_with_a_different_cjk_scale_factor(self) -> None:
        with self.assertRaisesRegex(ValueError, "--cn-scale-factor conflicts"):
            resolve("--cn", "--cn-scale-factor", "1.1", "--cjk-scale-factor", "1.2")

    def test_cn_scale_factor_alone_or_equal_still_applies(self) -> None:
        with self.assertLogs(logger, "WARNING"):
            cfg = resolve("--cn", "--cn-scale-factor", "1.1")
        self.assertEqual(cfg.cjk.common_options.scale_factor, (1.1, 1.1))
        with self.assertLogs(logger, "WARNING"):
            cfg = resolve(
                "--cn", "--cn-scale-factor", "1.1", "--cjk-scale-factor", "1.1"
            )
        self.assertEqual(cfg.cjk.common_options.scale_factor, (1.1, 1.1))

    def test_cn_narrow_conflicts_with_no_cjk_narrow(self) -> None:
        with self.assertRaisesRegex(ValueError, "--cn-narrow conflicts"):
            resolve("--cn", "--cn-narrow", "--no-cjk-narrow")


class ApplyFeaFileWarningTest(unittest.TestCase):
    def test_ignored_generator_options_are_reported(self) -> None:
        with self.assertLogs(logger, "WARNING") as logs:
            resolve(
                "--apply-fea-file",
                "--remove-tag-liga",
                "--no-infinite-arrow",
                "--normal",
            )
        message = "\n".join(logs.output)
        self.assertIn("--remove-tag-liga", message)
        self.assertIn("--no-infinite-arrow", message)
        self.assertIn("--normal", message)

    def test_no_warning_for_plain_apply_fea_file(self) -> None:
        with self.assertNoLogs(logger, "WARNING"):
            resolve("--apply-fea-file")


class CustomTagConfigTest(unittest.TestCase):
    def test_valid_custom_tag_list(self) -> None:
        cfg = resolve_with_config(
            {
                "custom_tag": [
                    {"source": "_bug_", "target": "[bug]"},
                    {"source": "_noqa_", "target": "(noqa)"},
                ]
            }
        )
        self.assertEqual(
            [(entry.source, entry.target) for entry in cfg.custom_tag],
            [("_bug_", "[bug]"), ("_noqa_", "(noqa)")],
        )
        self.assertEqual(
            cfg.to_build_record()["custom_tag"],
            [
                {"source": "_bug_", "target": "[bug]"},
                {"source": "_noqa_", "target": "(noqa)"},
            ],
        )

    def test_invalid_custom_tag_cases(self) -> None:
        cases = [
            ("not a list", {"_bug_": "[bug]"}, "array"),
            ("entry not object", ["_bug_"], "object"),
            ("empty source", [{"source": "", "target": "[]"}], "source"),
            ("empty target", [{"source": "__", "target": ""}], "target"),
            ("length mismatch", [{"source": "_bug_", "target": "[bu]"}], "length"),
            (
                "bad terminator",
                [{"source": "_bug_", "target": "[bug_"}],
                "First and last",
            ),
            (
                "missing start delimiter",
                [{"source": "asd", "target": "a]]"}],
                "First and last",
            ),
            ("too short", [{"source": "__", "target": "[]"}], "at least 3"),
            (
                "bad target char",
                [{"source": "_b1g_", "target": "[b1g]"}],
                "Middle characters",
            ),
            (
                "inner delimiter",
                [{"source": "_b]g_", "target": "[b]g]"}],
                "Middle characters",
            ),
            (
                "duplicate lookup",
                [
                    {"source": "_todo_", "target": "[todo]"},
                    {"source": "_TODO_", "target": "(todo)"},
                ],
                "duplicate lookup name",
            ),
        ]
        for label, value, pattern in cases:
            with (
                self.subTest(label=label),
                self.assertRaisesRegex(ValueError, pattern),
            ):
                resolve_with_config({"custom_tag": value})

    def test_apply_fea_file_warns_for_custom_tag(self) -> None:
        with self.assertLogs(logger, "WARNING") as logs:
            resolve_with_config(
                {"custom_tag": [{"source": "_bug_", "target": "[bug]"}]},
                "--apply-fea-file",
            )
        self.assertIn("custom_tag", "\n".join(logs.output))
