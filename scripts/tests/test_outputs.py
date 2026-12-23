import unittest
from dataclasses import replace
from pathlib import Path

from scripts.pipeline.cache import BuildCache
from scripts.pipeline.format.nerd_font.source import asset_inputs
from scripts.pipeline.selection import OutputPlanner
from scripts.tests.helpers import resolve


def outputs_for(*args: str) -> OutputPlanner:
    cfg = resolve(*args)
    return OutputPlanner(cfg, BuildCache(resolve("--no-cache")))


def wanted_names(outputs: OutputPlanner) -> list[str]:
    return [output.name for output in outputs.wanted()]


def closure(outputs: OutputPlanner, names: list[str]) -> set[str]:
    """Every output reachable from ``names`` through deps."""
    seen: set[str] = set()
    pending = list(names)
    while pending:
        name = pending.pop()
        if name not in seen:
            seen.add(name)
            pending.extend(outputs.get(name).deps())
    return seen


class WantedOutputsTest(unittest.TestCase):
    def test_defaults(self) -> None:
        self.assertEqual(wanted_names(outputs_for()), ["variable", "ttf", "otf"])

    def test_debug_drops_otf_and_woff2(self) -> None:
        outputs = outputs_for("--debug", "--format", "ttf,otf,woff2")
        self.assertEqual(wanted_names(outputs), ["ttf"])

    def test_nerd_font_choice_follows_variable_flag(self) -> None:
        self.assertEqual(wanted_names(outputs_for("--nf", "--format", "ttf"))[-1], "nf")
        outputs = outputs_for("--nf", "--nf-variable", "--cjk", "jp", "--cjk-variable")
        self.assertIn("nf-variable", wanted_names(outputs))

    def test_googlefonts_builds_only_base_formats(self) -> None:
        self.assertEqual(
            wanted_names(outputs_for("--googlefonts")), ["variable", "ttf", "otf"]
        )

    def test_cjk_outputs_are_named_per_locale_and_profile(self) -> None:
        outputs = outputs_for("--nf", "--cjk", "jp", "--cjk-both", "--format", "ttf")
        self.assertEqual(
            wanted_names(outputs), ["ttf", "nf", "nf-jp-static", "jp-static"]
        )

    def test_cjk_output_directory_cannot_alias_a_base_output(self) -> None:
        outputs = outputs_for("--cjk", "jp", "--format", "ttf", "--no-nf")
        outputs._cjk[0].locale = "TTF"
        with self.assertRaisesRegex(ValueError, "share output directory"):
            outputs._validate_output_directories()

    def test_cjk_output_directory_cannot_alias_reserved_directory(self) -> None:
        outputs = outputs_for("--cjk", "jp", "--format", "ttf", "--no-nf")
        outputs._cjk[0].locale = "archive"
        with self.assertRaisesRegex(ValueError, "reserved output directory"):
            outputs._validate_output_directories()

    def test_custom_cjk_locale_cannot_conflict_with_implicit_woff2_ttf_base(
        self,
    ) -> None:
        for locale in ("TTF", "ttf"):
            with self.subTest(locale=locale):
                base_cfg = resolve("--cjk", "jp", "--format", "woff2", "--no-nf")
                entry = base_cfg.get_selected_cjk_entries()[0]
                custom_entry = replace(
                    entry,
                    entry_id=f"custom:{locale.lower()}",
                    locale_name=locale,
                    build_config=replace(entry.build_config, locale_name=locale),
                )
                cfg = replace(
                    base_cfg, cjk=replace(base_cfg.cjk, entries=[custom_entry])
                )
                with self.assertRaisesRegex(ValueError, "share output directory"):
                    OutputPlanner(cfg, BuildCache(resolve("--no-cache")))


class DependencyTest(unittest.TestCase):
    def test_derived_outputs_read_the_plain_ttf(self) -> None:
        outputs = outputs_for("--format", "woff2,ttf-autohint", "--no-nf")
        self.assertEqual(outputs.get("woff2").deps(), ("ttf",))
        self.assertEqual(outputs.get("ttf-autohint").deps(), ("ttf",))

    def test_nerd_font_uses_hinted_ttf_only_when_hinting_is_on(self) -> None:
        self.assertEqual(
            outputs_for("--nf", "--hinted").get("nf").deps(), ("ttf-autohint",)
        )
        self.assertEqual(outputs_for("--nf", "--no-hinted").get("nf").deps(), ("ttf",))

    def test_cjk_static_depends_on_nerd_font_or_the_static_base(self) -> None:
        outputs = outputs_for("--nf", "--cjk", "jp", "--cjk-both", "--no-hinted")
        self.assertEqual(outputs.get("nf-jp-static").deps(), ("nf",))
        self.assertEqual(outputs.get("jp-static").deps(), ("ttf",))
        self.assertEqual(closure(outputs, ["jp-static"]), {"jp-static", "ttf"})

    def test_cjk_variable_depends_on_variable_nerd_font_when_enabled(self) -> None:
        outputs = outputs_for(
            "--nf", "--nf-variable", "--cjk", "jp", "--cjk-variable", "--no-hinted"
        )
        self.assertEqual(outputs.get("nf-jp-variable").deps(), ("nf-variable",))
        self.assertIn("variable", closure(outputs, ["nf-jp-variable"]))

    def test_cjk_variable_inline_nerd_font_tracks_asset_inputs(self) -> None:
        inline_cfg = resolve("--nf", "--cjk", "jp", "--cjk-variable")
        inline_outputs = OutputPlanner(inline_cfg, BuildCache(resolve("--no-cache")))
        self.assertTrue(
            set(asset_inputs(inline_cfg)).issubset(
                set(inline_outputs.get("nf-jp-variable").inputs())
            )
        )
        vf_nf_cfg = resolve("--nf", "--nf-variable", "--cjk", "jp", "--cjk-variable")
        vf_nf_outputs = OutputPlanner(vf_nf_cfg, BuildCache(resolve("--no-cache")))
        self.assertTrue(
            set(asset_inputs(vf_nf_cfg)).isdisjoint(
                set(vf_nf_outputs.get("nf-jp-variable").inputs())
            )
        )


class FilesTest(unittest.TestCase):
    def test_file_names(self) -> None:
        outputs = outputs_for("--format", "ttf,variable", "--least-styles", "--no-nf")
        root = Path("x")
        self.assertEqual(
            [p.name for p in outputs.get("ttf").files(root)],
            [
                "MapleMono-Regular.ttf",
                "MapleMono-Bold.ttf",
                "MapleMono-Italic.ttf",
                "MapleMono-BoldItalic.ttf",
            ],
        )
        self.assertEqual(
            [p.name for p in outputs.get("variable").files(root)],
            ["MapleMono[wght].ttf", "MapleMono-Italic[wght].ttf"],
        )
        self.assertTrue(
            all(p.suffix == ".woff2" for p in outputs.get("woff2").files(root))
        )

    def test_nerd_font_and_cjk_names_carry_their_labels(self) -> None:
        outputs = outputs_for("--nf", "--cjk", "jp", "--format", "ttf", "--debug")
        self.assertEqual(
            outputs.get("nf").files(Path("x"))[0].name,
            "MapleMonoDebug-NF-Regular.ttf",
        )
        cjk = outputs.get("nf-jp-static")
        self.assertEqual(cjk.dirname(), "NF-JP")
        self.assertEqual(
            cjk.files(Path("x"))[0].name, "MapleMonoDebug-NF-JP-Regular.ttf"
        )

    def test_keys_change_with_the_config_that_matters(self) -> None:
        plain = outputs_for("--format", "ttf")
        taller = outputs_for("--format", "ttf", "--line-height", "1.2")
        archived = outputs_for("--format", "ttf", "--archive")
        self.assertNotEqual(plain.key(plain.get("ttf")), taller.key(taller.get("ttf")))
        # Archiving does not change any font.
        self.assertEqual(plain.key(plain.get("ttf")), archived.key(archived.get("ttf")))

    def test_a_key_includes_what_the_output_is_made_from(self) -> None:
        plain = outputs_for("--format", "woff2", "--no-nf")
        taller = outputs_for("--format", "woff2", "--no-nf", "--line-height", "1.2")
        self.assertNotEqual(
            plain.key(plain.get("woff2")), taller.key(taller.get("woff2"))
        )


class StaleOrderTest(unittest.TestCase):
    def test_upstream_outputs_come_before_what_needs_them(self) -> None:
        outputs = outputs_for("--format", "ttf-autohint,otf", "--no-nf")
        self.assertEqual(
            [o.name for o in outputs.stale()], ["ttf", "ttf-autohint", "otf"]
        )

    def test_gftools_compiles_exactly_the_compiled_formats(self) -> None:
        outputs = outputs_for("--format", "variable,woff2,ttf-autohint", "--no-nf")
        self.assertEqual(
            [o.name for o in outputs.stale() if o.compiled], ["variable", "ttf"]
        )

    def test_unrequested_upstream_outputs_are_private(self) -> None:
        outputs = outputs_for("--format", "woff2", "--no-nf")
        layout = outputs.layout(outputs.stale())
        self.assertEqual(layout["woff2"], Path("fonts/Woff2"))
        self.assertEqual(layout["ttf"], Path("fonts/.cache/temp/internal/TTF"))


if __name__ == "__main__":
    unittest.main()
