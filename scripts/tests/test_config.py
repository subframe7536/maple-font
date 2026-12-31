import contextlib
import io
import unittest
from pathlib import Path

from scripts.config.cli.args import parse_args
from scripts.config.resolver import BuildConfigResolver
from scripts.font_ops.metrics import calculate_line_height_metrics
from scripts.tests.helpers import resolve, scratch
from scripts.utils.version import version_tag


class ConfigTest(unittest.TestCase):
    def test_invalid_line_height(self) -> None:
        with scratch() as tmp:
            resolver = BuildConfigResolver(tmp, version_tag=version_tag())
            for value in ("0", "-1", "NaN", "Infinity"):
                with self.subTest(value=value):
                    with self.assertRaisesRegex(ValueError, "line_height"):
                        resolve("--line-height", value)
                    Path(tmp, "config.json").write_text('{"line_height":' + value + "}")
                    with self.assertRaisesRegex(ValueError, "line_height"):
                        resolver.resolve_project_config()
        for factor in (0.000001, 100, 1e308):
            with self.assertRaisesRegex(ValueError, "line_height"):
                calculate_line_height_metrics(factor, (1020, -300))

    def test_defaults_come_from_config_json(self) -> None:
        cfg = resolve()
        self.assertEqual(cfg.family_name, "Maple Mono")
        self.assertEqual(cfg.formats, ["variable", "ttf", "otf"])
        self.assertFalse(cfg.nerd_font.enable)
        self.assertEqual(cfg.get_selected_cjk_entries(), [])

    def test_custom_family_name_keeps_inner_capitals(self) -> None:
        with scratch() as tmp:
            Path(tmp, "config.json").write_text('{"family_name": "my JetBrains NF"}')
            resolver = BuildConfigResolver(tmp, version_tag=version_tag())
            cfg = resolver.resolve(parse_args([]))
        self.assertEqual(cfg.family_name, "My JetBrains NF")
        self.assertEqual(cfg.family_name_compact, "MyJetBrainsNF")

    def test_cli_overrides_json(self) -> None:
        cfg = resolve("--format", "woff2,ttf", "--line-height", "1.2", "--nf")
        self.assertEqual(cfg.formats, ["woff2", "ttf"])
        self.assertEqual(cfg.line_height, 1.2)
        self.assertTrue(cfg.nerd_font.enable)

    def test_cjk_locale_and_output_shape(self) -> None:
        cfg = resolve("--cjk", "jp", "--cjk-variable")
        self.assertEqual(
            [e.locale_name for e in cfg.get_selected_cjk_entries()], ["JP"]
        )
        self.assertEqual(cfg.cjk_output_format, "variable")

    def test_googlefonts_rejects_font_customization_flags(self) -> None:
        for flags in (
            ["--nf"],
            ["--no-nf"],
            ["--no-hinted"],
            ["--debug"],
            ["--least-styles"],
            ["--format", "variable,ttf,otf"],
            ["--normal"],
            ["--width", "slim"],
            ["--feat", "ss01"],
            ["--disable-feat", "cv01"],
            ["--line-height", "1.3"],
            ["--cjk", "cn"],
        ):
            with (
                self.subTest(flags=flags),
                contextlib.redirect_stderr(io.StringIO()) as error,
            ):
                with self.assertRaises(SystemExit) as result:
                    resolve("--googlefonts", *flags)
                self.assertEqual(result.exception.code, 2)
                self.assertIn("fixed sources/config.yaml recipe", error.getvalue())

    def test_googlefonts_never_reads_config_json(self) -> None:
        args = parse_args(["--googlefonts", "--dry", "--qa", "--archive", "--no-cache"])
        with scratch() as tmp:
            Path(tmp, "config.json").write_text("invalid JSON")
            resolver = BuildConfigResolver(tmp, version_tag=version_tag())
            self.assertFalse(resolver.resolve(parse_args(["--googlefonts"])).cache)
            cfg = resolver.resolve(args)
            self.assertEqual(
                cfg.to_dict(),
                {
                    "googlefonts": True,
                    "recipe": "sources/config.yaml",
                    "formats": ["variable", "ttf", "otf"],
                    "qa": True,
                    "archive": True,
                    "cache": False,
                },
            )
            with self.assertRaisesRegex(ValueError, "Invalid JSON"):
                resolver.resolve(parse_args([]))

    def test_variable_nerd_font_needs_variable_cjk(self) -> None:
        with self.assertRaises(ValueError):
            resolve("--nf", "--nf-variable", "--cjk", "jp")

    def test_unknown_format_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            resolve("--format", "bogus")

    def test_cleanup_flag_is_removed(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            resolve("--cleanup")


if __name__ == "__main__":
    unittest.main()
