from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.feature.ast.builders import cls_states, ign, subst, subst_liga
from scripts.feature.ast.glyphs import cls, gly_seq
from scripts.feature.ast.glyphs import gly as ast_gly
from scripts.feature.ast.nodes import Clazz, Line, Lookup
from scripts.feature.base.clazz import cls_comma, cls_space
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Sequence

built_in_tag_text = [
    "trace",
    "debug",
    "info",
    "warn",
    "error",
    "fatal",
    "todo",
    "fixme",
    "note",
    "hack",
    "mark",
    "eror",
    "warning",
    "erro",
    "dbug",
    "crit",
    "alert",
    "success",
    "tracing",
    "critical",
    "bug",
    "review",
]


def tag_upper(text_list: list[str]):
    """
    Create ligature substitution rules for uppercase tag sequences.

    This function takes a list of text strings and generates ligature substitution rules
    for each text, where the text is converted to uppercase and wrapped in square brackets.

    Args:
        text_list (list[str]): A list of strings to be converted into tag ligature rules.

    Returns:
        list: A list of substitution rules where each rule replaces a sequence of
              uppercase characters enclosed in brackets with a corresponding ligature.

    Example:
        >>> tag_upper(['todo'])
        # Generates rule to substitute '[TODO]' with 'tag_todo.liga'
    """
    result = []

    for text in text_list:
        if text not in built_in_tag_text:
            logger.debug("Skip unknown tag ligature: tag=%s", text)
            continue

        source = ["["] + [g.upper() for g in text] + ["]"]
        result.append(
            subst_liga(
                source,
                target=f"tag_{text}.liga",
                lookup_name=f"tag_{text}",
                desc="".join(source),
            )
        )

    return result


def tag_any(text_list: list[str], cls_var: Clazz):
    """
    Generate substitution rules for tags based on a list of text strings.

    This function creates ligature substitution rules for tag-like structures,
    where each text string is converted into a tag format with parentheses.

    Args:
        text_list (list[str]): A list of strings to be converted into tag formats
        cls_var (ast.Clazz): A class variable used for ignoring specific glyph combinations

    Returns:
        list: A list of substitution rules (ast.subst_liga objects) for tag formations

    Example:
        >>> tag_any(['todo', 'fixme'], my_class)
        # Creates substitution rules for 'todo))' -> 'tag_hello.liga'
        # and 'fixme))' -> 'tag_fixme.liga'
    """
    result = []

    for text in text_list:
        if text not in built_in_tag_text:
            logger.debug("Skip unknown tag ligature: tag=%s", text)
            continue

        glyphs = [f"@{g.upper()}" for g in text] + [")", ")"]
        result.append(
            subst_liga(
                glyphs,
                target=f"tag_{text}.liga",
                lookup_name=f"tag_{text}_alt",
                desc=f"{text}))",
                extra_rules=[
                    ign([cls(":", "::", ","), cls_space], glyphs[0], glyphs[1:])
                ],
                ign_prefix=cls(
                    "(",
                    ".",
                    "..",
                    "...",
                    cls_comma,
                    ":",
                    "::",
                    "~",
                    gly_seq(">-", "end"),
                    gly_seq(">-", "end") + ".cv01",
                    "->",
                    ast_gly("->", ".cv01"),
                    "&",
                    ast_gly("&", ".cv01"),
                    "$",
                    ast_gly("$", ".cv01"),
                    "-",
                    gly_seq("-", "end"),
                    cls_var,
                ),
                ign_suffix=cls(";", ")", "."),
            )
        )

    return result


__map = {
    "<": "sharp_start",
    ">": "sharp_end",
    "(": "circle_start",
    ")": "circle_end",
    "[": "block_start",
    "]": "block_end",
}


def validate_custom_tag(source: str, target: str) -> None:
    if len(target) != len(source):
        raise ValueError(
            f"length of `source` ({len(source)}) must be equal to length of "
            f"`target` ({len(target)})."
        )
    if len(target) < 3:
        raise ValueError(
            "length of `target` must be at least 3 (delimiter + ASCII letters + delimiter)."
        )
    if target[0] not in __map or target[-1] not in __map:
        raise ValueError(
            f"First and last characters of `target` must be in {list(__map.keys())}, "
            f"current is '{target[0]}' and '{target[-1]}'"
        )
    for target_glyph in target[1:-1]:
        if not (target_glyph.isascii() and target_glyph.isalpha()):
            raise ValueError(
                f"Middle characters of `target` must be ASCII letters, "
                f"current is '{target_glyph}'"
            )


def _custom_tag_source(source: str) -> list[str | Clazz]:
    return [
        f"@{glyph.upper()}" if glyph.isascii() and glyph.isalpha() else ast_gly(glyph)
        for glyph in source
    ]


def custom_tag_lookup_name(source: str) -> str:
    source_list = _custom_tag_source(source)
    desc = []
    for item in source_list:
        if isinstance(item, str):
            desc.append(item.replace("@", ""))
        elif isinstance(item, Clazz):
            desc.append(f"_{item.name}_")
    return f"custom_tag_{'_'.join(desc)}"


def _custom_tag_target(target: str, bg_cls_dict: dict[str, Clazz]) -> list[str | Clazz]:
    target_list: list[str | Clazz] = []
    for target_glyph in target:
        if target_glyph in __map:
            target_list.append(f"{__map[target_glyph]}.bg")
        elif target_glyph.isascii() and target_glyph.isalpha():
            upper = target_glyph.upper()
            target_list.append(bg_cls_dict.get(upper, f"{upper}.bg"))
        else:
            raise ValueError(
                "All tag content must be ASCII letters or "
                f"{list(__map.keys())}, current is '{target_glyph}'"
            )
    return target_list


def _custom_tag_rules(
    source_list: list[str | Clazz], target_list: list[str | Clazz]
) -> list[Line]:
    substitutions: list[Line] = []
    for index in range(len(source_list), 0, -1):
        replacement = target_list[index - 1]
        if isinstance(replacement, Clazz):
            replacement = replacement.glyphs[0]
        substitutions.append(
            subst(
                target_list[: index - 1],
                source_list[index - 1],
                source_list[index:] or None,
                replacement,
            )
        )
    return substitutions


def tag_custom(
    content_list: list[tuple[str, str]],
    bg_cls_dict: dict[str, Clazz],
):
    """
    Generate custom tag lookup.
    Args:
        content_list (list[tuple[str, str]]): A list of tuples containing:
            - source: Original string sequence to match
            - target: Target pattern to replace with. Must follow these rules:
                - End with one of ["<", ">", "(", ")", "[", "]"]
                - Middle characters must be ASCII letters

        bg_cls_dict (dict[str, ast.Clazz]): Dictionary mapping uppercase letters to background
            class definitions
    Returns:
        ast.Lookup: A Lookup object containing the substitution rules, named with pattern
            "custom_tag_{target middle chars}".
    Example:
        >>> tag_custom("_TODO_", "(TODO)")
    """
    result = []
    for source, target in content_list:
        validate_custom_tag(source, target)
        source_list = _custom_tag_source(source)
        target_list = _custom_tag_target(target, bg_cls_dict)
        lookup_name = custom_tag_lookup_name(source)

        result.append(
            Lookup(
                name=lookup_name,
                desc=source,
                content=_custom_tag_rules(source_list, target_list),
            )
        )

    return result


def tag_suffix_colon(text_list: list[str]):
    result = []
    for text in text_list:
        text = text.lower()
        if text not in built_in_tag_text:
            raise Exception(
                f"tag with suffix `:` must be in {built_in_tag_text}, but '{text}' is not"
            )

        result.append(
            subst_liga(
                source=f"{text.upper()}:",
                target=f"tag_{text}.liga",
                lookup_name=f"{text}_colon",
            )
        )
    return result


def get_lookup(
    cls_var: Clazz,
    custom_tags: Sequence[tuple[str, str]] = (),
):
    # Dict to map letter and class.
    # Only letter that has uppercase variant will be added.
    # {"q": ast.Clazz("BgQ", ["Q", "Q.cv01"])}
    bg_cls_dict = {}
    for item in cls_var.glyphs:
        if not isinstance(item, Clazz):
            continue

        first = item.glyphs[0]
        if not isinstance(first, str) or len(first) > 1 or not first.isalpha():
            continue

        gly_list = [f"{first}.bg"]
        for gly in item.glyphs[1:]:
            if isinstance(gly, str) and gly.startswith(first):
                _, feat = gly.split(".", 1)
                gly_list.append(f"{first}.bg.{feat}")

        if len(gly_list) > 1:
            bg_cls_dict[first] = Clazz(f"Bg{first.capitalize()}", gly_list)

    return [
        cls_states(*bg_cls_dict.values()),
        tag_upper(built_in_tag_text),
        tag_any(["todo", "fixme"], cls_var),
        # =========================================================
        #                       Custom tags
        # ---------------------------------------------------------
        tag_custom(
            list(custom_tags),
            bg_cls_dict,
        ),
        # =========================================================
        #                Mark annotation in Xcode
        #             example: `// TODO: code review`
        #   Limitation: the first glyph before will be overlapped
        # ---------------------------------------------------------
        tag_suffix_colon(
            [
                # "todo",
                # "mark",
            ]
        ),
        # =========================================================
    ]
