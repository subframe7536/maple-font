from scripts.feature.ast.builders import ign, subst_liga
from scripts.feature.ast.glyphs import cls, gly
from scripts.feature.ast.nodes import Clazz
from scripts.feature.base.clazz import cls_question
from scripts.feature.calt._infinite_utils import InfiniteOptions
from scripts.feature.calt.whitespace import (
    brace,
    colon,
    multiple_compare,
    numbersign_underscore,
    upper,
)


def get_base_lookup():
    return [
        subst_liga(
            "[|",
            ign_prefix="[",
            ign_suffix=cls("]", "|"),
        ),
        subst_liga(
            "!!",
            ign_prefix="!",
            ign_suffix="!",
            extra_rules=[
                ign(["(", cls_question], "!", "!"),
                ign(["(", cls_question, "<"], "!", "!"),
            ],
        ),
        subst_liga(
            "||",
            ign_prefix=cls("|", "[", "<"),
            ign_suffix=cls("|", "]", ">"),
        ),
        subst_liga(
            2 * [cls_question.use()],
            target=gly("??"),
            desc="??",
            ign_prefix=cls_question,
            ign_suffix=cls_question,
        ),
        subst_liga(
            3 * [cls_question.use()],
            target=gly("???"),
            desc="???",
            ign_prefix=cls_question,
            ign_suffix=cls_question,
        ),
        subst_liga(
            "&&",
            ign_prefix="&",
            ign_suffix="&",
        ),
        subst_liga(
            "&&&",
            ign_prefix="&",
            ign_suffix="&",
        ),
        subst_liga(
            "//",
            ign_prefix="/",
            ign_suffix="/",
        ),
        subst_liga(
            "///",
            ign_prefix="/",
            ign_suffix="/",
        ),
        subst_liga(
            "/*",
            ign_prefix=cls("<", "/", "*"),
            ign_suffix=cls("/", "*", "."),
        ),
        subst_liga(
            "/**",
            ign_prefix=cls("<", "/", "*"),
            ign_suffix=cls("/", "*", "."),
        ),
        subst_liga(
            "*/",
            ign_prefix=cls("/", "*", "."),
            ign_suffix=cls("/", "*"),
        ),
        subst_liga(
            "++",
            ign_prefix=cls("+", ":"),
            ign_suffix=cls("+", ":"),
        ),
        subst_liga(
            "+++",
            ign_prefix="+",
            ign_suffix="+",
        ),
        subst_liga(
            ";;",
            ign_prefix=";",
            ign_suffix=";",
        ),
        subst_liga(
            ";;;",
            ign_prefix=";",
            ign_suffix=";",
        ),
        subst_liga(
            "..",
            ign_prefix=".",
            ign_suffix=cls(".", "<", cls_question),
        ),
        subst_liga(
            "...",
            ign_prefix=".",
            ign_suffix=cls(".", "<", cls_question),
        ),
        subst_liga(
            [cls_question.use(), gly(".")],  # TypeScript / Rust
            target=gly("?."),
            desc="?.",
            ign_prefix=cls_question,
            ign_suffix=cls(".", cls_question),
        ),
        subst_liga(
            ".=",  # Swift
            ign_prefix=".",
            ign_suffix=cls("=", ">"),
        ),
    ]


def get_lookup(cls_var: Clazz, options: InfiniteOptions):
    return [
        *upper.get_lookup(),
        # Swift/Kotlin range: match before colon operators consume its final "<".
        subst_liga("..<", ign_prefix=".", ign_suffix="<"),
        # Keep token prefixes before overlapping colon and hash lookups.
        subst_liga(
            [gly("."), cls_question.use()],  # Zig
            target=gly(".?"),
            desc=".?",
            ign_prefix=".",
            ign_suffix=cls_question,
        ),
        *numbersign_underscore.get_prefix_lookup(),
        *colon.get_lookup(options),
        subst_liga(
            "|]",
            ign_prefix=cls("[", "|"),
            ign_suffix="]",
        ),
        *numbersign_underscore.get_lookup(),
        *multiple_compare.get_lookup(cls_var),
        *brace.get_lookup(),
        *get_base_lookup(),
    ]
