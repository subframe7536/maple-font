import ast
import json
import unittest
from pathlib import Path
from typing import ClassVar

from scripts.feature import regular
from scripts.feature.ast.nodes import Line
from scripts.feature.calt import get_calt
from scripts.feature.catalog import (
    NORMAL_ENABLED_FEATURES,
    get_freeze_moving_rules,
    get_total_feat_dict,
)
from scripts.feature.compiler import generate_fea_string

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


if __name__ == "__main__":
    unittest.main()
