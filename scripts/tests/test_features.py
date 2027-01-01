import ast
import json
import plistlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import patch

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from ufoLib2 import Font
from vharfbuzz import Vharfbuzz

from scripts.feature import regular
from scripts.feature.apply.fonts import apply_ufo_substitutions
from scripts.feature.apply.source import (
    FeatureSubstitution,
    PreparedFeatureSource,
    _compile_feature_source,
    prepare_feature_source,
)
from scripts.feature.ast.glyphs import gly, glyph_name
from scripts.feature.ast.nodes import Line
from scripts.feature.calt import get_calt
from scripts.feature.calt.italic import get_lookup as get_italic_lookup
from scripts.feature.catalog import (
    NORMAL_ENABLED_FEATURES,
    get_freeze_moving_rules,
    get_total_feat_dict,
)
from scripts.feature.compiler import generate_fea_string
from scripts.font_ops.fonttools import TTFont
from scripts.font_ops.names import update_font_names
from scripts.pipeline.output import base_key
from scripts.tests.helpers import resolve, scratch

ROOT = Path(__file__).resolve().parents[2]


class FeatureSourcesTest(unittest.TestCase):
    def test_disabled_calt_has_only_placeholder_and_no_lookups(self) -> None:
        calt = get_calt(regular.cls_var, regular.cls_hex_letter, enabled=False)
        self.assertFalse(calt.has_lookup)
        self.assertEqual(
            [item.text if isinstance(item, Line) else item for item in calt.content],
            ["# Placeholder", "sub EMquad by space;"],
        )

    def test_committed_ufo_features_match_the_generator(self) -> None:
        """If this fails, run `uv run task.py fea` and inspect the diff."""
        for style, italic in (("Regular", False), ("Italic", True)):
            expected = generate_fea_string(
                is_italic=italic,
                is_cn=False,
                is_normal=False,
                is_calt=True,
                enable_infinite=True,
                enable_tag=True,
                remove_italic_calt=False,
            )
            actual = (ROOT / f"sources/MapleMono-{style}.ufo/features.fea").read_text(
                encoding="utf-8"
            )
            self.assertEqual(actual, expected, style)

    def test_committed_feature_metadata_matches_catalog(self) -> None:
        """If this fails, run `uv run task.py fea` and inspect the diff."""
        metadata = json.loads(
            (ROOT / "sources/features/metadata.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            metadata,
            {
                "moving_rules": get_freeze_moving_rules(),
                "normal_enabled": list(NORMAL_ENABLED_FEATURES),
                "features": get_total_feat_dict(),
            },
        )


def _regular_glyph_names() -> tuple[str, ...]:
    contents = ROOT / "sources/MapleMono-Regular.ufo/glyphs/contents.plist"
    return tuple(plistlib.loads(contents.read_bytes()))


def _prepare(*args: str) -> tuple[tuple[str, ...], PreparedFeatureSource]:
    names = _regular_glyph_names()
    with scratch() as issue_dir:
        prepared = prepare_feature_source(
            resolve(*args),
            glyph_names=names,
            issue_fea_dir=issue_dir,
            is_italic=False,
            is_cn=False,
            fea_path="",
        )
    return names, prepared


def _producer_lookups(font: TTFont, glyph: str) -> list[int]:
    """Indices of the single substitution lookups that output ``glyph``."""
    return [
        index
        for index, lookup in enumerate(font["GSUB"].table.LookupList.Lookup)
        if any(
            glyph in getattr(subtable, "mapping", {}).values()
            for subtable in lookup.SubTable
        )
    ]


class FrozenFeatureOrderTest(unittest.TestCase):
    def test_frozen_ss11_runs_after_the_calt_ligature_lookups(self) -> None:
        names, prepared = _prepare("--feat", "ss11")
        font = _compile_feature_source(prepared.source, names)
        self.addCleanup(font.close)
        calt = next(
            record.Feature.LookupListIndex
            for record in font["GSUB"].table.FeatureList.FeatureRecord
            if record.FeatureTag == "calt"
        )
        for ligature, frozen in (
            ("bar_equal.liga", "bar_equal.liga.ss11"),
            ("equal_slash_equal.liga", "slash_equal.liga.ss11"),
        ):
            # The frozen copy built inside calt has the highest lookup index.
            last = max(_producer_lookups(font, frozen))
            self.assertLess(max(_producer_lookups(font, ligature)), last, frozen)
            self.assertLess(last, max(calt), frozen)

    def test_frozen_ss11_skips_glyphs_replaced_by_frozen_cv67(self) -> None:
        names, prepared = _prepare("--feat", "cv67,ss11")
        font = _compile_feature_source(prepared.source, names)
        self.addCleanup(font.close)
        # Only the hoisted lookup of the ss11 feature block is left.
        self.assertEqual(len(_producer_lookups(font, "bar_equal.liga.ss11")), 1)

    def test_frozen_ss11_matches_glyphs_baked_by_frozen_cv62(self) -> None:
        _, prepared = _prepare("--feat", "cv62,ss11")
        start = prepared.source.index("lookup question_equal.liga.cv62.ss11.calt0 {")
        end = prepared.source.index("} question_equal.liga.cv62.ss11.calt0;", start)
        lookup = prepared.source[start:end]
        # question carries the cv62 outline, so the rule must match question.
        self.assertIn("sub question' equal by SPC;", lookup)
        self.assertNotIn("question.cv62", lookup)


class FrozenSubstitutionPrecedenceTest(unittest.TestCase):
    def assert_targets(self, features: str, expected: dict[str, str]) -> None:
        _, prepared = _prepare("--feat", features)
        chosen: dict[str, list[str]] = {}
        for substitution in prepared.substitutions:
            chosen.setdefault(substitution.source, []).append(substitution.target)
        for source, target in expected.items():
            self.assertEqual(chosen[source], [target], source)

    def test_cv65_replaces_the_cv01_glyph_it_chains_from(self) -> None:
        self.assert_targets("cv01,cv65", {"ampersand": "ampersand.cv65"})

    def test_cv63_wins_over_cv64(self) -> None:
        self.assert_targets(
            "cv63,cv64",
            {
                "less_equal.liga": "less_equal.liga.cv63",
                "greater_equal.liga": "greater_equal.liga.cv64",
            },
        )

    def test_cv64_wins_over_ss02(self) -> None:
        self.assert_targets(
            "ss02,cv64",
            {
                "less_equal.liga": "less_equal.liga.cv64",
                "greater_equal.liga": "greater_equal.liga.cv64",
            },
        )

    def test_cv68_wins_over_ss01(self) -> None:
        self.assert_targets(
            "ss01,cv68",
            {"equal_equal_equal.liga": "equal_equal_equal.liga.cv68"},
        )


def _feature_tags(source: str, names: tuple[str, ...]) -> set[str]:
    font = _compile_feature_source(source, names)
    try:
        return {r.FeatureTag for r in font["GSUB"].table.FeatureList.FeatureRecord}
    finally:
        font.close()


def _calt_rule_count(source: str, names: tuple[str, ...]) -> int:
    font = _compile_feature_source(source, names)
    try:
        gsub = font["GSUB"].table
        calt = next(
            r.Feature for r in gsub.FeatureList.FeatureRecord if r.FeatureTag == "calt"
        )
        return len(calt.LookupListIndex)
    finally:
        font.close()


class LigatureFeatureRemovalTest(unittest.TestCase):
    LIGATURE_TAGS = ("ss03", "ss07", "ss08", "ss09", "ss10", "ss11")

    def test_no_liga_removes_every_unfrozen_ligature_set(self) -> None:
        names, prepared = _prepare("--no-liga")
        tags = _feature_tags(prepared.source, names)
        for tag in self.LIGATURE_TAGS:
            self.assertNotIn(tag, tags)

    def test_no_liga_keeps_and_applies_a_frozen_set(self) -> None:
        names, prepared = _prepare("--no-liga", "--feat", "ss07")
        tags = _feature_tags(prepared.source, names)
        self.assertNotIn("ss08", tags)
        self.assertNotIn("ss09", tags)
        self.assertGreater(_calt_rule_count(prepared.source, names), 0)
        self.assertIn("relax_greater_greater.liga.calt0", prepared.source)

    def test_normal_no_liga_removes_the_sets_normal_enables(self) -> None:
        names, prepared = _prepare("--normal", "--no-liga")
        tags = _feature_tags(prepared.source, names)
        for tag in self.LIGATURE_TAGS:
            self.assertNotIn(tag, tags)
        self.assertNotIn("relax_greater_greater.liga.calt0", prepared.source)

    def test_normal_no_liga_keeps_an_explicit_set(self) -> None:
        _, prepared = _prepare("--normal", "--no-liga", "--feat", "ss07")
        self.assertIn("relax_greater_greater.liga.calt0", prepared.source)

    def test_explicit_normal_set_changes_the_build_cache_key(self) -> None:
        self.assertNotEqual(
            base_key(resolve("--normal", "--no-liga")),
            base_key(resolve("--normal", "--no-liga", "--feat", "ss07")),
        )

    @staticmethod
    def _unique_id(
        *args: str,
        postscript_name: str = "MapleMono-Regular",
        nerd_font: bool = False,
    ) -> str:
        font = TTFont()
        font["name"] = newTable("name")
        font["name"].names = []
        update_font_names(
            font,
            resolve(*args),
            family_name="Maple Mono",
            style_name="Regular",
            full_name="Maple Mono Regular",
            postscript_name=postscript_name,
            nerd_font=nerd_font,
        )
        unique_id = font["name"].getDebugName(3)
        assert unique_id is not None, "Expected a unique font identifier (name ID 3)"
        return unique_id

    def _enabled_sets(self, *args: str) -> set[str]:
        suffix = self._unique_id(*args).split("FL830;", 1)[1]
        return {
            item[1:]
            for item in suffix.split(";")
            if item.startswith("+") and item[1:] in self.LIGATURE_TAGS
        }

    def test_name_id_3_marks_only_nerd_font_outputs(self) -> None:
        name = "JetBrains-NFT-Regular"
        plain = self._unique_id(postscript_name=name)
        nerd_font = self._unique_id(postscript_name=name, nerd_font=True)
        self.assertNotIn(";NF", plain)
        self.assertIn(";NF", nerd_font)

    def test_name_id_3_follows_the_ligatures_that_are_kept(self) -> None:
        cases = {
            ("--normal", "--no-liga"): set(),
            ("--normal", "--no-liga", "--feat", "ss07"): {"ss07"},
            ("--normal", "--no-liga", "--feat", "ss08"): {"ss08"},
            ("--no-liga", "--feat", "ss07"): {"ss07"},
            ("--normal", "--liga"): {"ss07", "ss08"},
            ("--liga",): set(),
        }
        for flags, enabled in cases.items():
            with self.subTest(flags=flags):
                self.assertEqual(self._enabled_sets(*flags), enabled)
        ids = {
            self._unique_id("--normal", "--no-liga", *extra)
            for extra in ((), ("--feat", "ss07"), ("--feat", "ss08"))
        }
        self.assertEqual(len(ids), 3)

    def test_name_id_3_matches_the_effective_freeze_with_remove_tag_liga(
        self,
    ) -> None:
        self.assertIn("-ss03;", resolve("--remove-tag-liga").freeze_config_str)
        self.assertNotIn(
            "ss03", resolve("--apply-fea-file", "--remove-tag-liga").freeze_config_str
        )
        self.assertIn(
            "+ss03;",
            resolve("--remove-tag-liga", "--feat", "ss03").freeze_config_str,
        )

    def test_name_id_3_distinguishes_tag_removal_from_disabled_ss03(self) -> None:
        with patch(
            "scripts.config.resolver.BuildConfigResolver._read_json_config",
            return_value={"feature_freeze": {"ss03": "disable"}},
        ):
            self.assertNotEqual(self._unique_id(), self._unique_id("--remove-tag-liga"))
            for flag in ("--no-liga", "--apply-fea-file"):
                with self.subTest(flag=flag):
                    self.assertEqual(
                        self._unique_id(flag),
                        self._unique_id(flag, "--remove-tag-liga"),
                    )

    def test_default_normal_name_keeps_its_enabled_sets(self) -> None:
        self.assertEqual(
            resolve("--normal", "--liga").freeze_config_str,
            "+calt;+cv01;+cv02;+cv33;+cv34;+cv35;+cv36;+cv61;+cv62;+cv69;"
            "+ss05;+ss06;+ss07;+ss08;",
        )
        self.assertEqual(resolve("--liga").freeze_config_str, "+calt;")

    def test_remove_tag_liga_removes_ss03_only(self) -> None:
        names, prepared = _prepare("--remove-tag-liga")
        tags = _feature_tags(prepared.source, names)
        self.assertNotIn("ss03", tags)
        self.assertIn("ss07", tags)

    def _prepare_fea_file(self, *args: str) -> tuple[tuple[str, ...], str]:
        names = _regular_glyph_names()
        with scratch() as issue_dir:
            prepared = prepare_feature_source(
                resolve("--apply-fea-file", *args),
                glyph_names=names,
                issue_fea_dir=issue_dir,
                is_italic=False,
                is_cn=False,
                fea_path=str(ROOT / "sources" / "features" / "regular.fea"),
            )
        return names, prepared.source

    def test_apply_fea_file_keeps_ss03_with_or_without_remove_tag_liga(self) -> None:
        for flags in ((), ("--remove-tag-liga",)):
            with self.subTest(flags=flags):
                names, source = self._prepare_fea_file(*flags)
                self.assertIn("ss03", _feature_tags(source, names))

    def test_apply_fea_file_no_liga_still_removes_the_sets(self) -> None:
        names, source = self._prepare_fea_file("--no-liga")
        tags = _feature_tags(source, names)
        for tag in self.LIGATURE_TAGS:
            self.assertNotIn(tag, tags)

    def test_remove_tag_liga_keeps_and_applies_a_frozen_ss03(self) -> None:
        _, prepared = _prepare("--remove-tag-liga", "--feat", "ss03")
        self.assertIn(".calt0", prepared.source)
        self.assertIn("tag_todo.liga", prepared.source)

    def test_custom_tag_generated_and_skipped_with_remove_tag_liga(self) -> None:
        enabled = generate_fea_string(
            is_italic=False,
            enable_tag=True,
            custom_tags=(("_bug_", "[bug]"),),
        )
        self.assertIn("lookup custom_tag_underscore_B_U_G_underscore", enabled)
        self.assertIn("block_start.bg", enabled)
        self.assertIn("block_end.bg", enabled)

        disabled = generate_fea_string(
            is_italic=False,
            enable_tag=False,
            custom_tags=(("_bug_", "[bug]"),),
        )
        self.assertNotIn("custom_tag_underscore_B_U_G_underscore", disabled)

    def test_normal_with_disable_feat_keeps_family_name_and_excludes_disabled(
        self,
    ) -> None:
        cfg = resolve("--normal", "--disable-feat", "cv01,cv02")
        self.assertEqual(cfg.family_name, "Maple Mono Normal")
        names, prepared = _prepare("--normal", "--disable-feat", "cv01,cv02")
        substituted_tags = {sub.tag for sub in prepared.substitutions}
        self.assertNotIn("cv01", substituted_tags)
        self.assertNotIn("cv02", substituted_tags)
        self.assertIn("cv61", substituted_tags)
        tags = _feature_tags(prepared.source, names)
        self.assertNotIn("cv01", tags)
        self.assertNotIn("cv02", tags)


class ItalicCaltRemovalTest(unittest.TestCase):
    def test_italic_calt_removal_keeps_ff_and_tt(self) -> None:
        source = generate_fea_string(is_italic=True, remove_italic_calt=True)
        self.assertIn("# italic ff", source)
        self.assertIn("# italic tt", source)
        self.assertNotIn("# italic al", source)
        self.assertNotIn("# italic ll", source)

    def test_full_italic_lookup_is_unchanged(self) -> None:
        self.assertEqual(len(get_italic_lookup()), 15)
        self.assertEqual(len(get_italic_lookup(only_ff_tt=True)), 2)


class FrozenLigatureCompositeTest(unittest.TestCase):
    def test_ligature_composites_do_not_follow_a_baked_component(self) -> None:
        font = Font()
        for name, unicodes in (
            ("equal_equal.liga", []),
            ("equal_equal.liga.ss01", []),
            ("asciitilde_equal.liga.ss09", []),
            ("aacute", [0xE1]),
            ("a", [0x61]),
            ("a.cv01", []),
        ):
            font.newGlyph(name).unicodes = unicodes
        for name, size in (
            ("equal_equal.liga", 10),
            ("equal_equal.liga.ss01", 20),
            ("a", 10),
            ("a.cv01", 20),
        ):
            pen = font[name].getPen()
            pen.moveTo((0, 0))
            pen.lineTo((size, 0))
            pen.lineTo((size, size))
            pen.closePath()
        font["asciitilde_equal.liga.ss09"].getPen().addComponent(
            "equal_equal.liga", (1, 0, 0, 1, 0, 0)
        )
        font["aacute"].getPen().addComponent("a", (1, 0, 0, 1, 0, 0))
        designspace = SimpleNamespace(sources=[SimpleNamespace(font=font)])
        apply_ufo_substitutions(
            designspace,  # ty: ignore[invalid-argument-type]
            (
                FeatureSubstitution(
                    "ss01", "equal_equal.liga", "equal_equal.liga.ss01"
                ),
                FeatureSubstitution("cv01", "a", "a.cv01"),
            ),
        )
        self.assertEqual(font["equal_equal.liga"].getBounds(font), (0, 0, 20, 20))
        tilde = font["asciitilde_equal.liga.ss09"]
        self.assertEqual(tilde.components, [])
        self.assertEqual(tilde.getBounds(font), (0, 0, 10, 10))
        # Encoded composites keep following the frozen base glyph.
        self.assertEqual([c.baseGlyph for c in font["aacute"].components], ["a"])


class AstLayeringTest(unittest.TestCase):
    """glyphs <- nodes <- builders; nothing imports upwards, not even inside functions."""

    ALLOWED: ClassVar[dict[str, set[str]]] = {
        "glyphs.py": set(),
        "nodes.py": {"scripts.feature.ast.glyphs"},
        "builders.py": {"scripts.feature.ast.glyphs", "scripts.feature.ast.nodes"},
    }

    def test_imports_only_point_down(self) -> None:
        for name, allowed in self.ALLOWED.items():
            tree = ast.parse((ROOT / "scripts/feature/ast" / name).read_text("utf-8"))
            imported = {
                node.module
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("scripts.feature.ast")
            }
            self.assertLessEqual(imported, allowed, name)


def _make_shaping_fixture(path: Path, italic: bool, infinite: bool) -> Vharfbuzz:
    # Compile the complete generated GSUB with the real UFO glyph inventory.
    # Empty outlines keep this test independent of the font build pipeline.
    style = "Italic" if italic else "Regular"
    contents = ROOT / f"sources/MapleMono-{style}.ufo/glyphs/contents.plist"
    names = [
        ".notdef",
        *(g for g in plistlib.loads(contents.read_bytes()) if g != ".notdef"),
    ]
    cmap = {
        ord(c): glyph_name(c)
        for c in map(chr, range(33, 127))
        if glyph_name(c) in names
    }
    cmap[32] = "space"
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap(cmap)
    builder.setupGlyf({g: TTGlyphPen(None).glyph() for g in names})
    builder.setupHorizontalMetrics(dict.fromkeys(names, (600, 0)))
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "MapleTest", "styleName": style})
    builder.setupOS2()
    builder.setupPost()
    addOpenTypeFeaturesFromString(
        builder.font, generate_fea_string(is_italic=italic, enable_infinite=infinite)
    )
    builder.save(path)
    return Vharfbuzz(str(path))


def _shape_glyphs(font: Vharfbuzz, text: str, *, calt: bool = True) -> tuple[str, ...]:
    buf = font.shape(text, {"features": {"calt": calt}})
    return tuple(font.serialize_buf(buf, glyphsonly=True).split("|"))


def _liga_glyphs(text: str) -> tuple[str, ...]:
    return ("SPC",) * (len(text) - 1) + (gly(text),)


class ColonLigaturePrecedenceTest(unittest.TestCase):
    def test_operator_boundaries(self) -> None:
        right_arrows = [
            "=>",
            "->",
            "|>",
            "~>",
            "*>",
            "+>",
            "<*>",
            "<+>",
            "<~>",
            "<=>",
            "<==>",
            "<->",
            "==>",
            "-->",
            "|=>",
            "|->",
            "||>",
            "|||>",
            "<|>",
            "~~>",
            ">=>",
            ">->",
        ]
        left_operators = [
            "<=",
            ">=",
            "<-",
            "<=>",
            "<->",
            "<|",
            "<*>",
            "<+>",
            "<~>",
            ">=>",
            ">->",
            "<--",
            "<==",
            "<||",
            "<|||",
            "<~~",
            "<!--",
            "<#--",
        ]
        standalone = [
            "<:",
            ">:",
            ":<",
            ":>",
            "<:<",
            ">:>",
            ":<:",
            ":>:",
            ":=",
            "=:",
            "::",
            ":::",
            "</>",
            "..<",
            "!=",
            "!==",
            "?.",
            ".?",
            "|]",
            "]#",
            "#(",
            "#{",
            "#[",
            "#?",
            "#=",
            "/*",
            "/**",
            "</",
            "~-",
            "-~",
        ]
        cases = {
            **{arrow + ":": (*_liga_glyphs(arrow), "colon") for arrow in right_arrows},
            **{
                arrow + ":>": (*_liga_glyphs(arrow), "colon", "greater")
                for arrow in right_arrows
            },
            **{
                ":" + operator: ("colon", *_liga_glyphs(operator))
                for operator in left_operators
            },
            **{operator: _liga_glyphs(operator) for operator in standalone},
            "{:a=>:b}": (
                "braceleft",
                "colon",
                "a",
                *_liga_glyphs("=>"),
                "colon",
                "b",
                "braceright",
            ),
            "<:<=": ("less", "colon", *_liga_glyphs("<=")),
            "<:<-": ("less", "colon", *_liga_glyphs("<-")),
            "=>::": (*_liga_glyphs("=>"), *_liga_glyphs("::")),
            "..<:": (*_liga_glyphs("..<"), "colon"),
            "..</": (*_liga_glyphs("..<"), "slash"),
            "..<>": (*_liga_glyphs("..<"), "greater"),
            "..<:<": (*_liga_glyphs("..<"), *_liga_glyphs(":<")),
            "..<:>": (*_liga_glyphs("..<"), *_liga_glyphs(":>")),
            "..<||": (*_liga_glyphs("..<"), *_liga_glyphs("||")),
            "..<<": (*_liga_glyphs(".."), *_liga_glyphs("<<")),
            ":>-": (*_liga_glyphs(":>"), "hyphen"),
            ">:>-": (*_liga_glyphs(">:>"), "hyphen"),
            ":<!": (*_liga_glyphs(":<"), "exclam"),
            ":<#": (*_liga_glyphs(":<"), "numbersign"),
            "<:<!": (*_liga_glyphs("<:<"), "exclam"),
            "<:<#": (*_liga_glyphs("<:<"), "numbersign"),
            # Resolve overlapping tokens left-to-right.
            "!=>": (*_liga_glyphs("!="), "greater"),
            "!==>": (*_liga_glyphs("!=="), "greater"),
            "|>=>": (*_liga_glyphs("|>"), *_liga_glyphs("=>")),
            "<|>=>": (*_liga_glyphs("<|>"), *_liga_glyphs("=>")),
            "||>=>": (*_liga_glyphs("||>"), *_liga_glyphs("=>")),
            "|||>=>": (*_liga_glyphs("|||>"), *_liga_glyphs("=>")),
            "|>=": (*_liga_glyphs("|>"), "equal"),
            "?.=": (*_liga_glyphs("?."), "equal"),
            "?.==": (*_liga_glyphs("?."), *_liga_glyphs("==")),
            ".?:": (*_liga_glyphs(".?"), "colon"),
            "..?:": (*_liga_glyphs(".."), *_liga_glyphs("?:")),
            "...?:": (*_liga_glyphs("..."), *_liga_glyphs("?:")),
            "|]#": (*_liga_glyphs("|]"), "numbersign"),
            "|]#(": (*_liga_glyphs("|]"), *_liga_glyphs("#(")),
            "]#(": (*_liga_glyphs("]#"), "parenleft"),
            "]#{": (*_liga_glyphs("]#"), "braceleft"),
            "]#[": (*_liga_glyphs("]#"), "bracketleft"),
            "]]#[": ("bracketright", "bracketright", *_liga_glyphs("#[")),
            "]#?": ("bracketright", *_liga_glyphs("#?")),
            "]#_": ("bracketright", *_liga_glyphs("#_")),
            "#?:": (*_liga_glyphs("#?"), "colon"),
            "#=:": (*_liga_glyphs("#="), "colon"),
            "</*": (*_liga_glyphs("</"), "asterisk"),
            "</**": (*_liga_glyphs("</"), "asterisk", "asterisk"),
            "~-~": (*_liga_glyphs("~-"), "asciitilde"),
            "~-~~": (*_liga_glyphs("~-"), *_liga_glyphs("~~")),
            "~~-~": (*_liga_glyphs("~~"), *_liga_glyphs("-~")),
            "(?<=a)": tuple(map(glyph_name, "(?<=a)")),
            "(?=a)": tuple(map(glyph_name, "(?=a)")),
            "(?<!a)": tuple(map(glyph_name, "(?<!a)")),
        }
        for italic in (False, True):
            for infinite in (False, True):
                with scratch() as tmp:
                    font = _make_shaping_fixture(
                        Path(tmp) / "test.ttf", italic, infinite
                    )
                    for text, expected in cases.items():
                        with self.subTest(italic=italic, infinite=infinite, text=text):
                            self.assertEqual(_shape_glyphs(font, text), expected)
                            self.assertEqual(
                                _shape_glyphs(font, text, calt=False),
                                tuple(map(glyph_name, text)),
                            )


if __name__ == "__main__":
    unittest.main()
