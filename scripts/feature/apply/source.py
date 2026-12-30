from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fontTools.feaLib import ast as fea_ast
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.feaLib.parser import Parser

from scripts.config.normalize import normalize_feature_freeze
from scripts.feature.catalog import (
    LIGATURE_FEATURES,
    TAG_LIGATURE_FEATURES,
    get_freeze_moving_rules,
)
from scripts.feature.compiler import generate_fea_string
from scripts.font_ops.fonttools import TTFont
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Mapping

    from scripts.config.base import ResolvedConfig


@dataclass(frozen=True, slots=True)
class FeatureSubstitution:
    tag: str
    source: str
    target: str


@dataclass(frozen=True, slots=True)
class PreparedFeatureSource:
    source: str
    substitutions: tuple[FeatureSubstitution, ...]


def _feature_source(
    config: ResolvedConfig,
    *,
    is_italic: bool,
    is_cn: bool,
    fea_path: str,
) -> tuple[str, Path | None]:
    if config.apply_fea_file:
        if not fea_path:
            return "", None
        path = Path(fea_path)
        logger.debug("Load feature file: path=%s", path)
        return path.read_text(encoding="utf-8"), path

    return (
        generate_fea_string(
            is_italic=is_italic,
            is_cn=is_cn,
            is_normal=config.feature.normal,
            # Keep lookup definitions available when calt is disabled. The
            # parsed feature tree detaches them from calt without deleting
            # lookups referenced by other features.
            is_calt=True,
            enable_infinite=config.infinite_arrow,
            enable_tag=not config.remove_tag_liga,
            remove_italic_calt=config.feature_freeze["cv35"]
            .upper()
            .startswith("ENABLE")
            and not config.feature_freeze["cv46"].upper().startswith("ENABLE"),
        ),
        None,
    )


def _write_feature_issue(
    issue_fea_dir: str | Path,
    feature_source: str,
    *,
    is_italic: bool,
    is_cn: bool,
) -> Path:
    issue_path = Path(issue_fea_dir) / "issue.fea"
    banner = f"Prepared feature with italic={is_italic}, cn={is_cn}"
    issue_path.write_text(
        f"# {banner}\n\n{feature_source}",
        encoding="utf-8",
    )
    return issue_path


def _parse_feature_source(
    feature_source: str,
    feature_path: Path | None,
    glyph_names: tuple[str, ...],
) -> fea_ast.FeatureFile:
    if feature_path is not None:
        return Parser(
            feature_path,
            glyphNames=glyph_names,
            includeDir=feature_path.parent,
        ).parse()
    return Parser(StringIO(feature_source), glyphNames=glyph_names).parse()


def _remap_feature_glyphs(node: object, aliases: Mapping[str, str]) -> None:
    """Resolve source glyph names without changing lookup names or labels."""
    seen: set[int] = set()

    def visit(node: object) -> None:
        if isinstance(node, (list, tuple)):
            for item in node:
                visit(item)
            return
        if not isinstance(node, fea_ast.Element) or id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, fea_ast.GlyphName):
            node.glyph = aliases.get(node.glyph, node.glyph)
        elif isinstance(node, fea_ast.GlyphClass):
            renamed = [aliases.get(name, name) for name in node.glyphs]
            if renamed != node.glyphs:
                node.glyphs = renamed
                # Render expanded ranges using the actual glyph names.
                node.original = []
        else:
            if isinstance(node, fea_ast.LigatureSubstStatement):
                node.replacement = aliases.get(node.replacement, node.replacement)
            for value in vars(node).values():
                visit(value)

    visit(node)


def _feature_blocks(
    feature_file: fea_ast.FeatureFile,
) -> dict[str, list[fea_ast.FeatureBlock]]:
    blocks: dict[str, list[fea_ast.FeatureBlock]] = {}
    for statement in feature_file.statements:
        if isinstance(statement, fea_ast.FeatureBlock):
            blocks.setdefault(statement.name, []).append(statement)
    return blocks


def _non_rule_statements(statements: list[Any]) -> list[Any]:
    return [
        statement
        for statement in statements
        if isinstance(statement, (fea_ast.Comment, fea_ast.NestedBlock))
    ]


def _mentions_glyph(node: object, names: frozenset[str]) -> bool:
    if isinstance(node, (list, tuple)):
        return any(_mentions_glyph(item, names) for item in node)
    return isinstance(node, fea_ast.GlyphName) and node.glyph in names


def _matches_baked_glyph(statement: Any, baked: frozenset[str]) -> bool:
    """Whether a rule matches a glyph that a frozen substitution already replaced."""
    return any(
        _mentions_glyph(getattr(statement, field, None), baked)
        for field in ("prefix", "glyphs", "glyph", "suffix", "chainContexts")
    )


def _moving_statements(
    statements: list[Any],
    suffix: str,
    substitutions: tuple[FeatureSubstitution, ...],
) -> list[Any]:
    # Frozen single substitutions copy the target outline into the source
    # glyph, so at runtime the moved rules see the target where the frozen font
    # has the source. Rules matching the source never run at runtime, and rules
    # matching the target must match the source instead.
    baked = frozenset(substitution.source for substitution in substitutions)
    aliases: dict[str, str] = {}
    for substitution in substitutions:
        aliases.setdefault(substitution.target, substitution.source)
    result: list[Any] = []
    for statement in statements:
        if isinstance(statement, fea_ast.LookupBlock):
            # A hoisted lookup would be built before every lookup nested in
            # calt. A uniquely named copy is built inside calt, after the
            # lookups that create the ligature glyphs it matches.
            copy = deepcopy(statement)
            copy.name = f"{statement.name}{suffix}"
            copy.statements = [
                rule
                for rule in copy.statements
                if not _matches_baked_glyph(rule, baked)
            ]
            result.append(copy)
        elif isinstance(
            statement,
            (
                fea_ast.LookupReferenceStatement,
                fea_ast.AlternateSubstStatement,
                fea_ast.ChainContextSubstStatement,
                fea_ast.IgnoreSubstStatement,
                fea_ast.LigatureSubstStatement,
                fea_ast.MultipleSubstStatement,
                fea_ast.ReverseChainSingleSubstStatement,
                fea_ast.SingleSubstStatement,
            ),
        ) and not _matches_baked_glyph(statement, baked):
            result.append(deepcopy(statement))
    _remap_feature_glyphs(result, aliases)
    return result


def _insert_definitions_before_features(
    feature_file: fea_ast.FeatureFile, definitions: list[Any]
) -> None:
    if not definitions:
        return
    index = next(
        (
            index
            for index, statement in enumerate(feature_file.statements)
            if isinstance(statement, fea_ast.FeatureBlock)
        ),
        len(feature_file.statements),
    )
    feature_file.statements[index:index] = definitions


def _disable_calt(
    feature_file: fea_ast.FeatureFile, calt_blocks: list[fea_ast.FeatureBlock]
) -> list[Any]:
    definitions: list[Any] = []
    for block in calt_blocks:
        definitions.extend(
            statement
            for statement in block.statements
            if isinstance(
                statement, (fea_ast.GlyphClassDefinition, fea_ast.LookupBlock)
            )
        )
        block.statements = _non_rule_statements(block.statements)
    for block in (
        statement
        for statement in feature_file.statements
        if isinstance(statement, fea_ast.FeatureBlock)
    ):
        block.statements = [
            statement
            for statement in block.statements
            if not (
                isinstance(statement, fea_ast.FeatureReferenceStatement)
                and statement.featureName == "calt"
            )
        ]
    return definitions


def _remove_unfrozen_ligature_features(
    freeze_config: dict[str, str], config: ResolvedConfig
) -> None:
    """Drop ligature stylistic sets that the build options remove.

    ``--no-liga`` removes every ligature feature and ``--remove-tag-liga`` the
    tag ones, except with ``--apply-fea-file``, which uses the file as it is.
    A feature the user froze on (``--feat`` or ``feature_freeze``) is
    kept and applied, so an explicit choice wins over the removal. Sets that
    only ``--normal`` enables count as removable.
    Features that only select glyphs made by ``calt`` need no handling: they
    become no-ops once ``calt`` is empty.

    Editors that turn ``calt`` off in the default font still get these
    ligatures when the user turns the sets on. That runtime behavior is left
    unchanged, since the sets are separate opt-in features.
    """
    removed: tuple[str, ...] = ()
    if not config.enable_ligature:
        removed = LIGATURE_FEATURES
    elif config.remove_tag_liga and not config.apply_fea_file:
        removed = TAG_LIGATURE_FEATURES
    for tag in removed:
        # ``--normal`` enables some sets implicitly; only an explicit choice
        # may override the removal.
        if freeze_config.get(tag) != "1" or tag in config.feature.normal_implied:
            freeze_config[tag] = "-1"


def _rewrite_frozen_feature(
    blocks: dict[str, list[fea_ast.FeatureBlock]],
    calt_blocks: list[fea_ast.FeatureBlock],
    freeze_config: dict[str, str],
    substitutions: tuple[FeatureSubstitution, ...],
    *,
    enable_calt: bool,
) -> list[Any]:
    definitions: list[Any] = []
    moving_rules = frozenset(get_freeze_moving_rules())
    for tag, status in freeze_config.items():
        if tag == "calt" or (matching_blocks := blocks.get(tag)) is None:
            continue
        if status == "-1":
            for block in matching_blocks:
                definitions.extend(
                    statement
                    for statement in block.statements
                    if isinstance(
                        statement, (fea_ast.GlyphClassDefinition, fea_ast.LookupBlock)
                    )
                )
                block.statements = _non_rule_statements(block.statements)
        elif (
            status == "1"
            and (enable_calt or tag in LIGATURE_FEATURES)
            and tag in moving_rules
        ):
            moving: list[Any] = [
                statement for block in matching_blocks for statement in block.statements
            ]
            for block in matching_blocks:
                rewritten: list[Any] = []
                for statement in block.statements:
                    if isinstance(statement, fea_ast.GlyphClassDefinition):
                        definitions.append(statement)
                    elif isinstance(statement, fea_ast.LookupBlock):
                        definitions.append(statement)
                        rewritten.append(fea_ast.LookupReferenceStatement(statement))
                    else:
                        rewritten.append(statement)
                block.statements = rewritten
            for index, calt_block in enumerate(calt_blocks):
                calt_block.statements.extend(
                    _moving_statements(moving, f".calt{index}", substitutions)
                )
    return definitions


def _rewrite_feature_tree(
    feature_file: fea_ast.FeatureFile,
    freeze_config: dict[str, str],
    substitutions: tuple[FeatureSubstitution, ...],
) -> None:
    blocks = _feature_blocks(feature_file)
    calt_blocks = [
        statement
        for statement in feature_file.statements
        if isinstance(statement, fea_ast.FeatureBlock) and statement.name == "calt"
    ]
    enable_calt = freeze_config.get("calt") == "1"

    if not enable_calt:
        _insert_definitions_before_features(
            feature_file, _disable_calt(feature_file, calt_blocks)
        )
    _insert_definitions_before_features(
        feature_file,
        _rewrite_frozen_feature(
            blocks,
            calt_blocks,
            freeze_config,
            substitutions,
            enable_calt=enable_calt,
        ),
    )


def _compile_feature_source(
    feature_source: str,
    glyph_names: tuple[str, ...],
) -> TTFont:
    font = TTFont(recalcTimestamp=False)
    font.setGlyphOrder(list(glyph_names))
    addOpenTypeFeaturesFromString(font, feature_source)
    return font


def _single_substitutions(
    font: TTFont,
    freeze_config: dict[str, str],
) -> tuple[FeatureSubstitution, ...]:
    if "GSUB" not in font:
        return ()
    gsub = font["GSUB"].table
    if gsub.FeatureList is None or gsub.LookupList is None:
        return ()
    feature_records = {
        record.FeatureTag: record.Feature
        for record in gsub.FeatureList.FeatureRecord
        if record.FeatureTag != "calt"
    }
    moving_rules = frozenset(get_freeze_moving_rules())
    mappings: list[tuple[int, str, Mapping[str, str]]] = []
    for tag, status in freeze_config.items():
        if status != "1" or tag in moving_rules:
            continue
        feature = feature_records.get(tag)
        if feature is None:
            continue
        for lookup_index in feature.LookupListIndex:
            lookup = gsub.LookupList.Lookup[lookup_index]
            if lookup.LookupType not in (1, 7):
                continue
            for subtable in lookup.SubTable:
                if lookup.LookupType == 7:
                    if getattr(subtable, "ExtensionLookupType", None) != 1:
                        continue
                    subtable = getattr(subtable, "ExtSubTable", None)
                    if subtable is None:
                        continue
                mapping = getattr(subtable, "mapping", None)
                if not mapping:
                    continue
                mappings.append((lookup_index, tag, mapping))
    # At runtime lookups run in index order, and a glyph that an earlier lookup
    # replaced is the input of later lookups. Resolve the final glyph per source.
    mappings.sort(key=lambda item: item[0])
    sources = dict.fromkeys(source for _, _, mapping in mappings for source in mapping)
    result: list[FeatureSubstitution] = []
    for source in sources:
        glyph, tag = source, ""
        for _, lookup_tag, mapping in mappings:
            if glyph in mapping:
                glyph, tag = mapping[glyph], lookup_tag
        result.append(FeatureSubstitution(tag, source, glyph))
    return tuple(result)


def prepare_feature_source(
    config: ResolvedConfig,
    *,
    glyph_names: tuple[str, ...],
    issue_fea_dir: str | Path,
    is_italic: bool,
    is_cn: bool,
    fea_path: str,
    glyph_aliases: Mapping[str, str] | None = None,
) -> PreparedFeatureSource:
    """Resolve feature input, apply freeze policy, and collect outline mappings."""
    source, source_path = _feature_source(
        config,
        is_italic=is_italic,
        is_cn=is_cn,
        fea_path=fea_path,
    )
    if not source:
        return PreparedFeatureSource("", ())

    freeze_config = normalize_feature_freeze(
        config.feature_freeze,
        config.enable_ligature,
    )
    _remove_unfrozen_ligature_features(freeze_config, config)
    try:
        aliases = {}
        if glyph_aliases:
            names = set(glyph_names)
            aliases = {
                alias: name
                for alias, name in glyph_aliases.items()
                if alias not in names and name in names
            }
        feature_file = _parse_feature_source(
            source, source_path, (*glyph_names, *aliases)
        )
        if aliases:
            _remap_feature_glyphs(feature_file, aliases)
        moving_rules = frozenset(get_freeze_moving_rules())
        needs_substitutions = any(
            status == "1" and tag not in moving_rules
            for tag, status in freeze_config.items()
        )
        if needs_substitutions:
            original_source = feature_file.asFea()
            feature_font = _compile_feature_source(original_source, glyph_names)
            try:
                substitutions = _single_substitutions(feature_font, freeze_config)
            finally:
                feature_font.close()
        else:
            substitutions = ()
        _rewrite_feature_tree(feature_file, freeze_config, substitutions)
        return PreparedFeatureSource(feature_file.asFea(), substitutions)
    except Exception as error:
        issue_path = _write_feature_issue(
            issue_fea_dir,
            source,
            is_italic=is_italic,
            is_cn=is_cn,
        )
        raise SyntaxError(
            f"Error preparing feature source: {error}\n\n"
            f"See feature source in {issue_path}"
        ) from error
