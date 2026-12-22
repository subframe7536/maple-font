"""Trim the CN-only feature source to the glyphs that exist in a merged font."""

from __future__ import annotations

from io import StringIO
from typing import Any

from fontTools.feaLib import ast as fea_ast
from fontTools.feaLib.parser import Parser

Statements = list[Any]


class CNFeatureFilter:
    """Keep only CN-only substitution statements whose glyphs exist in the font."""

    def __init__(
        self, glyph_set: set[str], disabled_tags: set[str] | None = None
    ) -> None:
        self.glyph_set = glyph_set
        self.disabled = disabled_tags or set()
        self.defined_lookups: set[str] = set()

    def __call__(self, fea_source: str) -> str:
        parsed = Parser(StringIO(fea_source)).parse()
        parsed.statements = self.filter_statements(parsed.statements)
        # Remove lookup references pointing to filtered-out lookups.
        self.collect_lookups(parsed.statements)
        parsed.statements = [
            stmt
            for stmt in self.prune_refs(parsed.statements)
            if not isinstance(stmt, fea_ast.FeatureBlock) or self.has_rules(stmt)
        ]
        return parsed.asFea()

    def filter_statements(self, statements: Statements) -> Statements:
        glyph_set = self.glyph_set
        kept: Statements = []
        for stmt in statements:
            if isinstance(stmt, fea_ast.SingleSubstStatement):
                if all(
                    g in glyph_set
                    for expr in (*stmt.glyphs, *stmt.replacements)
                    for g in expr.glyphSet()
                ):
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.LigatureSubstStatement):
                if stmt.replacement in glyph_set and all(
                    g in glyph_set for group in stmt.glyphs for g in group.glyphSet()
                ):
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.GlyphClassDefinition):
                stmt.glyphs.glyphs = [
                    g
                    for g in stmt.glyphs.glyphs
                    if not isinstance(g, str) or g in glyph_set
                ]
                if stmt.glyphs.glyphs:
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.FeatureBlock) and stmt.name in self.disabled:
                # Drop the disabled feature block while preserving any nested
                # lookup/class definitions that other features may reference.
                hoisted = [
                    child
                    for child in stmt.statements
                    if isinstance(
                        child, (fea_ast.GlyphClassDefinition, fea_ast.LookupBlock)
                    )
                ]
                kept.extend(self.filter_statements(hoisted))
            elif isinstance(stmt, (fea_ast.LookupBlock, fea_ast.FeatureBlock)):
                stmt.statements = self.filter_statements(stmt.statements)
                has_rules = any(
                    not isinstance(
                        s,
                        (
                            fea_ast.Comment,
                            fea_ast.LanguageStatement,
                            fea_ast.NestedBlock,
                        ),
                    )
                    for s in stmt.statements
                )
                if has_rules:
                    kept.append(stmt)
            else:
                kept.append(stmt)
        return kept

    def collect_lookups(self, statements: Statements) -> None:
        for stmt in statements:
            if isinstance(stmt, fea_ast.LookupBlock):
                self.defined_lookups.add(stmt.name)
                self.collect_lookups(stmt.statements)
            elif isinstance(stmt, fea_ast.FeatureBlock):
                self.collect_lookups(stmt.statements)

    def prune_refs(self, statements: Statements) -> Statements:
        kept: Statements = []
        for stmt in statements:
            if isinstance(stmt, fea_ast.LookupReferenceStatement):
                if stmt.lookup.name in self.defined_lookups:
                    kept.append(stmt)
            elif isinstance(stmt, (fea_ast.LookupBlock, fea_ast.FeatureBlock)):
                stmt.statements = self.prune_refs(stmt.statements)
                kept.append(stmt)
            else:
                kept.append(stmt)
        return kept

    @staticmethod
    def has_rules(block: Any) -> bool:
        """True when a feature block still substitutes or references something."""
        return any(
            isinstance(
                rule,
                (
                    fea_ast.SingleSubstStatement,
                    fea_ast.LigatureSubstStatement,
                    fea_ast.LookupBlock,
                    fea_ast.LookupReferenceStatement,
                ),
            )
            for rule in block.statements
        )
