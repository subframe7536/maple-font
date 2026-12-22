from __future__ import annotations

import ast
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


class ModuleBoundaryTest(unittest.TestCase):
    def test_base_font_pipeline_has_no_cjk_dependency(self) -> None:
        for module_name in (
            "base.py",
            "compiler.py",
            "derived.py",
            "sources.py",
        ):
            modules = imported_modules(SCRIPTS_DIR / "pipeline" / module_name)
            self.assertFalse(
                any(module.startswith("scripts.cjk") for module in modules),
                module_name,
            )

    def test_feature_ast_layers_do_not_import_upwards(self) -> None:
        ast_dir = SCRIPTS_DIR / "feature" / "ast"
        allowed = {
            "glyphs.py": set(),
            "nodes.py": {"scripts.feature.ast.glyphs"},
            "builders.py": {"scripts.feature.ast.glyphs", "scripts.feature.ast.nodes"},
        }
        for file_name, expected in allowed.items():
            with self.subTest(module=file_name):
                modules = {
                    module
                    for module in imported_modules(ast_dir / file_name)
                    if module.startswith("scripts.feature.ast")
                }
                self.assertLessEqual(modules, expected)

    def test_runtime_context_has_no_cjk_io_dependency(self) -> None:
        modules = imported_modules(SCRIPTS_DIR / "config" / "runtime.py")
        self.assertFalse(any(module.startswith("scripts.cjk") for module in modules))

    def test_cjk_builder_has_no_config_resolver_dependency(self) -> None:
        modules = imported_modules(SCRIPTS_DIR / "cjk" / "builder" / "runner.py")
        self.assertNotIn("scripts.config.resolver", modules)

    def test_config_base_has_no_browser_dependency(self) -> None:
        modules = imported_modules(SCRIPTS_DIR / "config" / "base.py")
        self.assertNotIn("scripts.in_browser", modules)

    def test_config_resolver_does_not_reexport_runtime_context(self) -> None:
        source = (SCRIPTS_DIR / "config" / "resolver.py").read_text(encoding="utf-8")
        self.assertNotIn("BuildRuntimeContext", source)

    def test_cjk_config_modules_do_not_depend_on_building(self) -> None:
        for path in (
            SCRIPTS_DIR / "cjk" / "config" / "__init__.py",
            SCRIPTS_DIR / "cjk" / "config" / "models.py",
            SCRIPTS_DIR / "cjk" / "config" / "parser.py",
            SCRIPTS_DIR / "cjk" / "cli.py",
            SCRIPTS_DIR / "cjk" / "masters.py",
            SCRIPTS_DIR / "cjk" / "paths.py",
        ):
            with self.subTest(path=path.name):
                modules = imported_modules(path)
                self.assertFalse(
                    any(module.startswith("scripts.cjk.builder") for module in modules)
                )

    def test_cjk_assets_do_not_depend_on_pipeline_or_builder(self) -> None:
        modules = imported_modules(SCRIPTS_DIR / "cjk" / "assets.py")
        self.assertFalse(
            any(module.startswith("scripts.pipeline") for module in modules)
        )
        self.assertFalse(
            any(module.startswith("scripts.cjk.builder") for module in modules)
        )
