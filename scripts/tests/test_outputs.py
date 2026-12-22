import unittest
from pathlib import Path

from scripts.pipeline import cjk
from scripts.pipeline.build import FONT_OUTPUTS, wanted_outputs
from scripts.tests.helpers import resolve


def closure(cfg, names):
    """Every output reachable from ``names`` through deps."""
    outputs = {**FONT_OUTPUTS, **{o.name: o for o in cjk.outputs(cfg)}}
    seen: list[str] = []
    pending = list(names)
    while pending:
        name = pending.pop()
        if name not in seen:
            seen.append(name)
            pending.extend(outputs[name].deps(cfg))
    return seen


class WantedOutputsTest(unittest.TestCase):
    def test_defaults(self) -> None:
        self.assertEqual(wanted_outputs(resolve()), ["variable", "ttf", "otf"])

    def test_debug_drops_otf_and_woff2(self) -> None:
        cfg = resolve("--debug", "--format", "ttf,otf,woff2")
        self.assertEqual(wanted_outputs(cfg), ["ttf"])

    def test_nerd_font_choice_follows_variable_flag(self) -> None:
        self.assertEqual(wanted_outputs(resolve("--nf", "--format", "ttf"))[-1], "nf")
        cfg = resolve("--nf", "--nf-variable", "--cjk", "jp", "--cjk-variable")
        self.assertIn("nf-variable", wanted_outputs(cfg))

    def test_googlefonts_builds_only_base_formats(self) -> None:
        cfg = resolve("--googlefonts")
        self.assertEqual(wanted_outputs(cfg), ["variable", "ttf", "otf"])

    def test_cjk_outputs_are_named_per_locale_and_profile(self) -> None:
        cfg = resolve("--nf", "--cjk", "jp", "--cjk-both", "--format", "ttf")
        names = [o.name for o in cjk.outputs(cfg)]
        self.assertEqual(names, ["nf-jp-static", "jp-static"])


class DependencyTest(unittest.TestCase):
    def test_derived_outputs_read_the_plain_ttf(self) -> None:
        cfg = resolve("--format", "woff2,ttf-autohint", "--no-nf")
        self.assertEqual(FONT_OUTPUTS["woff2"].deps(cfg), ("ttf",))
        self.assertEqual(FONT_OUTPUTS["ttf-autohint"].deps(cfg), ("ttf",))

    def test_nerd_font_uses_hinted_ttf_only_when_hinting_is_on(self) -> None:
        self.assertEqual(
            FONT_OUTPUTS["nf"].deps(resolve("--nf", "--hinted")), ("ttf-autohint",)
        )
        self.assertEqual(
            FONT_OUTPUTS["nf"].deps(resolve("--nf", "--no-hinted")), ("ttf",)
        )

    def test_cjk_static_depends_on_nerd_font_or_the_static_base(self) -> None:
        cfg = resolve("--nf", "--cjk", "jp", "--cjk-both", "--no-hinted")
        nf_out, plain = cjk.outputs(cfg)
        self.assertEqual(nf_out.deps(cfg), ("nf",))
        self.assertEqual(plain.deps(cfg), ("ttf",))
        self.assertEqual(set(closure(cfg, [plain.name])), {"jp-static", "ttf"})

    def test_cjk_variable_depends_on_variable_nerd_font_when_enabled(self) -> None:
        cfg = resolve("--nf", "--nf-variable", "--cjk", "jp", "--cjk-variable")
        (out,) = cjk.outputs(cfg)
        self.assertEqual(out.deps(cfg), ("nf-variable",))
        self.assertIn("variable", closure(cfg, [out.name]))


class FilesTest(unittest.TestCase):
    def test_file_names(self) -> None:
        cfg = resolve("--format", "ttf,variable,woff2", "--least-styles", "--no-nf")
        root = Path("x")
        self.assertEqual(
            [p.name for p in FONT_OUTPUTS["ttf"].files(cfg, root)],
            [
                "MapleMono-Regular.ttf",
                "MapleMono-Bold.ttf",
                "MapleMono-Italic.ttf",
                "MapleMono-BoldItalic.ttf",
            ],
        )
        self.assertEqual(
            [p.name for p in FONT_OUTPUTS["variable"].files(cfg, root)],
            ["MapleMono[wght].ttf", "MapleMono-Italic[wght].ttf"],
        )
        self.assertTrue(
            all(p.suffix == ".woff2" for p in FONT_OUTPUTS["woff2"].files(cfg, root))
        )

    def test_nerd_font_and_cjk_names_carry_their_labels(self) -> None:
        cfg = resolve("--nf", "--cjk", "jp", "--format", "ttf", "--debug")
        self.assertEqual(
            FONT_OUTPUTS["nf"].files(cfg, Path("x"))[0].name,
            "MapleMonoDebug-NF-Regular.ttf",
        )
        (out,) = cjk.outputs(cfg)
        self.assertEqual(out.name, "nf-jp-static")
        self.assertEqual(out.dirname(cfg), "NF-JP")
        self.assertEqual(
            out.files(cfg, Path("x"))[0].name, "MapleMonoDebug-NF-JP-Regular.ttf"
        )

    def test_keys_change_with_the_config_that_matters(self) -> None:
        plain = resolve("--format", "ttf")
        taller = resolve("--format", "ttf", "--line-height", "1.2")
        self.assertNotEqual(
            FONT_OUTPUTS["ttf"].key(plain), FONT_OUTPUTS["ttf"].key(taller)
        )
        # Archiving does not change any font.
        self.assertEqual(
            FONT_OUTPUTS["ttf"].key(plain),
            FONT_OUTPUTS["ttf"].key(resolve("--format", "ttf", "--archive")),
        )


if __name__ == "__main__":
    unittest.main()
