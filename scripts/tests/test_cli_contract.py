from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

from scripts.config import cli
from scripts.config.cli import parse_args

PROJECT_ROOT = Path(__file__).resolve().parents[2]


BUILD_OPTION_CONTRACT = {
    ("-h", "--help"),
    ("-v", "--version"),
    ("-d", "--dry"),
    ("--debug",),
    ("-n", "--normal"),
    ("--standard-zero",),
    ("--legacy-thin-weight-class",),
    ("--feat",),
    ("--apply-fea-file",),
    ("--hinted",),
    ("--no-hinted",),
    ("--liga",),
    ("--no-liga",),
    ("--infinite-arrow",),
    ("--no-infinite-arrow",),
    ("--remove-tag-liga",),
    ("--line-height",),
    ("--width",),
    ("--format",),
    ("--ttf-only",),
    ("--least-styles",),
    ("--no-cache",),
    ("--cleanup",),
    ("--archive",),
    ("--googlefonts",),
    ("--qa",),
    ("--nf", "--nerd-font"),
    ("--no-nf", "--no-nerd-font"),
    ("--nf-mono",),
    ("--nf-propo",),
    ("--nf-variable",),
    ("--font-patcher",),
    ("--cjk",),
    ("--cjk-variable",),
    ("--cjk-narrow",),
    ("--cjk-lang",),
    ("--cjk-scale-factor",),
    ("--cjk-scale-punctuation-factor",),
    ("--cjk-hinted",),
    ("--no-cjk-hinted",),
    ("--cjk-both",),
    ("--cn",),
    ("--no-cn",),
    ("--cn-narrow",),
    ("--cn-scale-factor",),
    ("--cn-both",),
    ("--cn-rebuild",),
}


VALID_BUILD_OPTION_CASES = (
    (["--dry"], "dry", True),
    (["--debug"], "debug", True),
    (["--normal"], "normal", True),
    (["--standard-zero"], "standard_zero", True),
    (["--legacy-thin-weight-class"], "legacy_thin_weight_class", True),
    (["--feat", "zero,cv01"], "feat", ["zero", "cv01"]),
    (["--apply-fea-file"], "apply_fea_file", True),
    (["--hinted"], "hinted", True),
    (["--no-hinted"], "hinted", False),
    (["--liga"], "liga", True),
    (["--no-liga"], "liga", False),
    (["--infinite-arrow"], "infinite_arrow", True),
    (["--no-infinite-arrow"], "infinite_arrow", False),
    (["--remove-tag-liga"], "remove_tag_liga", True),
    (["--line-height", "1.2"], "line_height", 1.2),
    (["--width", "slim"], "width", "slim"),
    (["--format", "ttf,woff2"], "formats", ["ttf", "woff2"]),
    (["--ttf-only"], "ttf_only", True),
    (["--least-styles"], "least_styles", True),
    (["--no-cache"], "cache", False),
    ([], "cache", True),
    (["--cleanup"], "cleanup", True),
    (["--archive"], "archive", True),
    (["--googlefonts"], "googlefonts", True),
    (["--qa"], "qa", True),
    (["--nf"], "nerd_font", True),
    (["--no-nf"], "nerd_font", False),
    (["--nf-mono"], "nf_mono", True),
    (["--nf-propo"], "nf_propo", True),
    (["--nf-variable"], "nf_variable", True),
    (["--font-patcher"], "font_patcher", True),
    (["--cjk", "cn,jp", "--cjk", "kr"], "cjk", ["cn,jp", "kr"]),
    (["--cjk-variable"], "cjk_variable", True),
    (["--cjk-narrow"], "cjk_narrow", True),
    (["--cjk-lang", "Latn, Hans"], "cjk_lang", "Latn, Hans"),
    (["--cjk-scale-factor", "1.1,0.9"], "cjk_scale_factor", (1.1, 0.9)),
    (
        ["--cjk-scale-punctuation-factor", "1.0,0.95"],
        "cjk_scale_punctuation_factor",
        (1.0, 0.95),
    ),
    (["--cjk-hinted"], "cjk_hinted", True),
    (["--no-cjk-hinted"], "cjk_hinted", False),
    (["--cjk-both"], "cjk_both", True),
    (["--cn"], "cn", True),
    (["--no-cn"], "cn", False),
    (["--cn-narrow"], "cn_narrow", True),
    (["--cn-scale-factor", "1.1"], "cn_scale_factor", (1.1, 1.1)),
    (["--cn-both"], "cn_both", True),
    (["--cn-rebuild"], "cn_rebuild", True),
)


class PublicCliContractTest(unittest.TestCase):
    def run_cli(
        self,
        *args: str,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update(extra_env or {})
        return subprocess.run(
            [sys.executable, *args],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_build_help_short_and_long_options_are_equivalent(self) -> None:
        long_help = self.run_cli("build.py", "--help")
        short_help = self.run_cli("build.py", "-h")

        self.assertEqual(long_help.returncode, 0)
        self.assertEqual(short_help.returncode, 0)
        self.assertEqual(short_help.stdout, long_help.stdout)
        self.assertIn("Feature Options:", long_help.stdout)
        self.assertIn("Build Options:", long_help.stdout)
        self.assertIn("CJK Options:", long_help.stdout)
        self.assertEqual(long_help.stderr, "")
        self.assertEqual(short_help.stderr, "")

    def test_build_option_surface_matches_the_explicit_contract(self) -> None:
        option_surface = {
            tuple(action.option_strings)
            for action in cli.build_parser(version="v7.9")._actions
            if action.option_strings
        }

        self.assertEqual(option_surface, BUILD_OPTION_CONTRACT)

    def test_every_build_option_accepts_a_representative_value(self) -> None:
        for args, attribute, expected in VALID_BUILD_OPTION_CASES:
            with self.subTest(args=args):
                parsed = parse_args(args, version="v7.9")

                self.assertEqual(getattr(parsed, attribute), expected)

    def test_build_option_aliases_are_equivalent(self) -> None:
        aliases = (
            (["-d"], ["--dry"], "dry"),
            (["-n"], ["--normal"], "normal"),
            (["--nerd-font"], ["--nf"], "nerd_font"),
            (["--no-nerd-font"], ["--no-nf"], "nerd_font"),
        )
        for alias, canonical, attribute in aliases:
            with self.subTest(alias=alias):
                alias_value = getattr(parse_args(alias), attribute)
                canonical_value = getattr(parse_args(canonical), attribute)

                self.assertEqual(alias_value, canonical_value)

    def test_invalid_or_conflicting_build_options_fail_as_usage_errors(self) -> None:
        cases = (
            ["--width", "wide"],
            ["--format", "zip"],
            ["--cjk-variable", "woff2"],
            ["--cjk-scale-factor", "1,2,3"],
            ["--cjk-scale-punctuation-factor", "1,2,3"],
            ["--hinted", "--no-hinted"],
            ["--liga", "--no-liga"],
            ["--infinite-arrow", "--no-infinite-arrow"],
            ["--nf", "--no-nf"],
            ["--cn", "--no-cn"],
        )
        for args in cases:
            with self.subTest(args=args):
                with (
                    redirect_stderr(StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    parse_args(args)

                self.assertEqual(error.exception.code, 2)

    def test_task_help_lists_all_public_commands(self) -> None:
        result = self.run_cli("task.py", "--help")

        self.assertEqual(result.returncode, 0)
        for command in (
            "nf",
            "fea",
            "designspace",
            "release",
            "cjk",
            "publish",
        ):
            self.assertIn(command, result.stdout)
        self.assertNotIn("googlefonts", result.stdout)

    def test_build_googlefonts_and_qa_dry_run_contract(self) -> None:
        result = self.run_cli(
            "build.py",
            "--dry",
            "--googlefonts",
            "--qa",
            "--normal",
            extra_env={"GITHUB_ACTIONS": "true"},
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        resolved = json.loads(result.stdout)
        self.assertEqual(resolved["behavior"]["formats"], ["variable", "ttf", "otf"])
        self.assertTrue(resolved["behavior"]["googlefonts"])
        self.assertTrue(resolved["behavior"]["qa"])
        self.assertFalse(resolved["nerd_font"]["enable"])
        self.assertFalse(resolved["feature"]["hinted"])
        self.assertTrue(resolved["feature"]["normal"])

    def test_build_googlefonts_rejects_conflicting_cli_flags(self) -> None:
        for bad_args in (
            ("--googlefonts", "--nf"),
            ("--googlefonts", "--format", "ttf"),
            ("--googlefonts", "--cjk", "cn"),
            ("--googlefonts", "--hinted"),
        ):
            with self.subTest(bad_args=bad_args):
                result = self.run_cli("build.py", "--dry", *bad_args)
                self.assertNotEqual(result.returncode, 0)

    def test_invalid_build_argument_returns_argparse_error(self) -> None:
        result = self.run_cli("build.py", "--unknown-option")

        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized arguments: --unknown-option", result.stderr)

    def test_ci_dry_run_keeps_json_on_stdout_and_logs_warning_to_stderr(self) -> None:
        result = self.run_cli(
            "build.py",
            "--dry",
            "--ttf-only",
            extra_env={"GITHUB_ACTIONS": "true"},
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["behavior"]["formats"], ["ttf"])
        self.assertEqual(
            result.stderr,
            "[WARNING] [system] --ttf-only is deprecated; use --format ttf instead\n",
        )

    def test_log_level_can_suppress_warnings_without_changing_dry_run_json(
        self,
    ) -> None:
        result = self.run_cli(
            "build.py",
            "--dry",
            "--ttf-only",
            extra_env={"GITHUB_ACTIONS": "true", "MAPLE_LOG_LEVEL": "ERROR"},
        )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["behavior"]["formats"], ["ttf"])
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
