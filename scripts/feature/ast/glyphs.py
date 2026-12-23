"""Glyph name normalization shared by the feature AST nodes and builders.

This module must not import ``nodes``: ``Clazz.state()`` renders through ``cls``.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Literal, Protocol, runtime_checkable


@runtime_checkable
class GlyphClass(Protocol):
    """A named glyph class that can be referenced as ``@name``."""

    def use(self) -> str: ...


GlyphLike = str | GlyphClass | Sequence[str | GlyphClass] | None


def _flatten_glyphs(data) -> Iterator:
    if isinstance(data, Sequence) and not isinstance(data, str):
        for item in data:
            yield from _flatten_glyphs(item)
    else:
        yield data


_PUNCTUATION_MAP = {
    "{": "braceleft",
    "}": "braceright",
    "[": "bracketleft",
    "]": "bracketright",
    "(": "parenleft",
    ")": "parenright",
    "<": "less",
    ">": "greater",
    ".": "period",
    ",": "comma",
    "-": "hyphen",
    "_": "underscore",
    "=": "equal",
    "+": "plus",
    ":": "colon",
    ";": "semicolon",
    "?": "question",
    "!": "exclam",
    "@": "at",
    "#": "numbersign",
    "$": "dollar",
    "%": "percent",
    "^": "asciicircum",
    "&": "ampersand",
    "*": "asterisk",
    "'": "quotesingle",
    '"': "quotedbl",
    "/": "slash",
    "\\": "backslash",
    "|": "bar",
    "`": "grave",
    "~": "asciitilde",
}

_PUNCTUATION_CN_MAP = {
    "“": "quotedblleft",
    "”": "quotedblright",
    "‘": "quoteleft",  # noqa: RUF001
    "’": "quoteright",  # noqa: RUF001
    "…": "ellipsis",
    "—": "emdash",
}


def glyph_name(g: str | GlyphClass | Sequence[str | GlyphClass] | None) -> str:
    if not g:
        return ""
    if isinstance(g, GlyphClass):
        return g.use()
    if isinstance(g, str):
        if g in _PUNCTUATION_MAP:
            return _PUNCTUATION_MAP[g]
        if g in _PUNCTUATION_CN_MAP:
            return _PUNCTUATION_CN_MAP[g]
        return g
    if isinstance(g, Sequence):
        return " ".join(glyph_name(item) for item in g)
    raise TypeError(f"{g}({type(g)}) is invalid for glyph_name")


def glyph_prefix(data: str | GlyphClass | Sequence[str | GlyphClass] | None) -> str:
    if data:
        return glyph_name(data) + " "
    return ""


def glyph_suffix(data: str | GlyphClass | Sequence[str | GlyphClass] | None) -> str:
    if data:
        return " " + glyph_name(data)
    return ""


def parse_glyph(g: str | GlyphClass):
    if isinstance(g, str) and len(g) > 1 and g[0] in _PUNCTUATION_MAP:
        return "_".join(map(glyph_name, list(g))) + ".liga"
    return glyph_name(g)


SPC = "SPC"


def gly(
    g: str | GlyphClass | Sequence[str | GlyphClass], suffix: str = "", overwrite=False
):
    """
    Normalize glyph name.

    If no suffix and ``len(g) > 1``, suffix is ``".liga"``;
    else suffix is ``""``

    >>> gly("_")
    "underline"
    >>> gly("++")
    "plus_plus.liga"
    >>> gly("cl")
    "c_l.liga"
    >>> gly("--", ".suffix")
    "hyphen_hyphen.liga.suffix"
    >>> gly("--", ".suffix", True)
    "hyphen_hyphen.suffix"
    """
    if not isinstance(g, GlyphClass) and len(g) > 1:
        suf = suffix if overwrite else (".liga" + suffix)
        return "_".join(map(glyph_name, list(g))) + suf
    return glyph_name(g) + suffix


def gly_seq(g: str | list[str], variant: Literal["sta", "mid", "end"]):
    """
    >>> gly_seq("{", "sta")
    "braceleft.sta.seq"
    """
    return gly(g, f".{variant}.seq", True)


def cls(
    glyphs: str | GlyphClass | Sequence[str | GlyphClass], *rest: str | GlyphClass
) -> str:
    """
    Generate inline class.

    >>> cls(["a", "@", "++", cl])
    "[a at plus_plus.liga @cl]"
    >>> cls("b", "_", "--", cl)
    "[b underscore hyphen_hyphen.liga @cl]"
    """
    glyphs_list = list(_flatten_glyphs(glyphs)) + list(rest)
    return "[" + " ".join([parse_glyph(g) for g in glyphs_list]) + "]"
