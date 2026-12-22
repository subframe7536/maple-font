import contextlib
import io
import unittest

from scripts.tests.helpers import resolve


class ConfigTest(unittest.TestCase):
    def test_defaults_come_from_config_json(self) -> None:
        cfg = resolve()
        self.assertEqual(cfg.family_name, "Maple Mono")
        self.assertEqual(cfg.formats, ["variable", "ttf", "otf"])
        self.assertFalse(cfg.nerd_font.enable)
        self.assertEqual(cfg.get_selected_cjk_entries(), [])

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

    def test_googlefonts_rejects_nerd_font_flags(self) -> None:
        with self.assertRaises(ValueError):
            resolve("--googlefonts", "--nf")

    def test_variable_nerd_font_needs_variable_cjk(self) -> None:
        with self.assertRaises(ValueError):
            resolve("--nf", "--nf-variable", "--cjk", "jp")

    def test_unknown_format_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            resolve("--format", "bogus")


if __name__ == "__main__":
    unittest.main()
