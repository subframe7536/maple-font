from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.feature.ast.glyphs import (
    SPC,
    gly,
    glyph_name,
    glyph_prefix,
    glyph_suffix,
    parse_glyph,
)
from scripts.feature.ast.nodes import (
    EMPTY_FEAT_SYMBOL,
    CharacterVariant,
    Clazz,
    FeatureWithDocs,
    GlyphContext,
    Line,
    Lookup,
    StylisticSet,
    flatten_to_lines,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


def __subst(source: str, target: str) -> Line:
    return Line(f"sub {source} by {target};")


def cls_states(*cls: Clazz) -> list[Line]:
    """
    Declare classes with prefix empty line.
    """
    return [Line(""), *flatten_to_lines(cls)]


def create(content: list, indent=2) -> str:
    lines = []
    for line in flatten_to_lines(content):
        # Skip duplicate empty lines
        if not line.text and lines and not lines[-1].text:
            continue

        # Add spacing before features and lookups
        if (
            lines
            and lines[-1].text
            and not lines[-1].text.startswith("#")
            and (
                line.text.startswith("#")
                or (line.text.startswith("lookup") and not line.text.endswith(";"))
                or (line.text.startswith("feature ") and line.text.endswith("{"))
            )
        ):
            lines.append(Line(""))

        lines.append(line)

    return "\n".join(f"{' ' * (indent * line.level)}{line.text}" for line in lines)


def langsys(script: str, lang: str) -> Line:
    return Line(f"languagesystem {script} {lang};")


def lang(lang: str) -> Line:
    return Line(f"language {lang};")


def script(script: str) -> Line:
    return Line(f"script {script};")


def subst(
    prefix: str | Clazz | Sequence[str | Clazz] | None,
    glyph: str | Clazz,
    suffix: str | Clazz | Sequence[str | Clazz] | None,
    replace: str | Clazz,
) -> Line:
    """
    Generate substitution line.

    >>> subst(["-"], "b", cls, "d")
    Line("sub hyphen b' @cls by d;")
    """
    marker = "'"
    if not prefix and not suffix:
        marker = ""
    return __subst(
        f"{glyph_prefix(prefix)}{glyph_name(glyph)}{marker}{glyph_suffix(suffix)}",
        f"{glyph_name(replace)}",
    )


def subst_map(
    glyphs: str | list[str],
    source_suffix: str = "",
    target_suffix: str = "",
) -> list[Line]:
    """
    Generate substitution lines for a list of glyphs with a specified suffix.

    >>> subst_map(["Q", "all", gly("{{")], target_suffix=".cv01")
    [
        Line("sub Q by Q.cv01;"),
        Line("sub all by all.cv01;"),
        Line("sub braceleft_braceleft.liga by braceleft_braceleft.liga.cv01;")
    ]
    """
    result = []

    if isinstance(glyphs, str):
        glyphs = [glyphs]

    for g in glyphs:
        _g = parse_glyph(g)
        result.append(__subst(f"{_g}{source_suffix}", f"{_g}{target_suffix}"))

    return result


def subst_liga(
    source: str | list[str],
    target: str | None = None,
    lookup_name: str | None = None,
    desc: str | None = None,
    surround: list[tuple[GlyphContext, GlyphContext]] | None = None,
    ign_prefix: str | Clazz | None = None,
    ign_suffix: str | Clazz | None = None,
    extra_rules: list[Line] | None = None,
) -> Lookup:
    """
    Generate substitution lines for target ligature.

    Default ``target`` is ``gly(source)``

    Default ``lookup_name`` is ``target``

    Args:
        source: The glyphs to form the ligature (e.g., "!=" or ["!", "="]).
        target: The ligature glyph name; defaults to ``gly(source)``.
        lookup_name: Name of the lookup block; defaults to ``target``.
        desc: Content of comment before the lookup block; defaults to ``sources``,
            or ``lookup_name`` if ``sources`` is ``list``.
        surround: List of (prefix, suffix) tuples specifying contexts for substitution.
            Each prefix/suffix is ``Sequence[str | Clazz]``.
            If empty, generates basic substitution rules without context.
        ign_prefix: Prefix glyphs that prevent the ligature
        ign_suffix: Suffix glyphs that prevent the ligature
        extra_rules: List of rules between the main rules and the
            generated ignore rules in lookup block.

    Returns:
        list[Line]: Lines forming a lookup block with substitution rules.

    Examples:
        >>> subst_liga("!=", ign_prefix="!" extra_rules=[ign("a", "b", "c")])
        [
            Line("lookup exclam_equal.liga {"),
            Line("ignore sub exclam exclam' equal;"),
            Line("ignore sub a b' c;"),
            Line("sub exclam' equal by SPC;"),
            Line("sub SPC equal' by exclam_equal.liga;"),
            Line("} lookup exclam_equal.liga;")
        ]
        >>> subst_liga("!=", surround=[((["a","b"], "c")), (cls, ["a","c"])])
        [
            Line("lookup exclam_equal.liga {"),
            Line("sub a b exclam' equal c by SPC;"),
            Line("sub @cls exclam' equal a c by SPC;"),
            Line("sub a b SPC equal' c by exclam_equal.liga;"),
            Line("sub @cls SPC equal' a c by exclam_equal.liga;"),
            Line("} lookup exclam_equal.liga;")
        ]
    """
    if surround is None:
        surround = []
    source_arr = list(source)
    if not target:
        target = gly(source)
    if not lookup_name:
        lookup_name = target
    if not desc:
        desc = source if isinstance(source, str) else lookup_name
    if extra_rules is None:
        extra_rules = []

    def to_list(item):
        if item is None:
            return []
        if isinstance(item, (str, Clazz)):
            return [item]
        return list(item)

    generated_ignores = []
    if ign_prefix:
        generated_ignores.append(ign(ign_prefix, source_arr[0], source_arr[1:]))
    if ign_suffix:
        generated_ignores.append(
            ign(None, source_arr[0], [*source_arr[1:], ign_suffix])
        )

    subst_rules = []
    if not surround:
        surround = [([], [])]

    for prfx, sfx in surround:
        prfx_list = to_list(prfx)
        sfx_list = to_list(sfx)
        n = len(source_arr)

        for i in range(n - 1):
            subst_prefix = prfx_list + [SPC] * i
            subst_suffix = source_arr[i + 1 :] + sfx_list
            subst_rules.insert(0, subst(subst_prefix, source_arr[i], subst_suffix, SPC))

        subst_prefix = prfx_list + [SPC] * (n - 1)
        subst_rules.insert(0, subst(subst_prefix, source_arr[-1], sfx_list, target))

    return Lookup(
        lookup_name,
        desc,
        generated_ignores + extra_rules + subst_rules,
    )


def ign(
    prefix: str | Clazz | Sequence[str | Clazz] | None,
    glyph: str | Clazz,
    suffix: str | Clazz | Sequence[str | Clazz] | None,
) -> Line:
    """
    Generate ignore rule.

    >>> ign("{", "b", ["c", "d"])
    Line("ignore sub braceleft b' c d;")
    >>> ign(["_", "_"], "b", cls)
    Line("ignore sub underscore underscore b' @cls;")
    """
    return Line(
        f"ignore sub {glyph_prefix(prefix)}{glyph_name(glyph)}'{glyph_suffix(suffix)};"
    )


EMPTY_FEAT_CONTENT = [Line("# Placeholder"), subst(None, "EMquad", None, "space")]


def clone_empty(feature: FeatureWithDocs, desc_prefix: str = ""):
    if isinstance(feature, CharacterVariant):
        return CharacterVariant(
            id=feature.id,
            desc=desc_prefix + EMPTY_FEAT_SYMBOL + feature.desc,
            content=EMPTY_FEAT_CONTENT,
            version=feature.version,
            example=feature.example,
        )
    if isinstance(feature, StylisticSet):
        return StylisticSet(
            id=feature.id,
            desc=desc_prefix + EMPTY_FEAT_SYMBOL + feature.desc,
            content=EMPTY_FEAT_CONTENT,
            version=feature.version,
            example=feature.example,
        )
    raise Exception(f"Unkown feature: {feature.tag}")


def filter_empty(features: list[FeatureWithDocs], full: bool):
    if full:
        return features

    return list(filter(lambda x: EMPTY_FEAT_SYMBOL not in x.desc, features))
