from scripts.feature import ast
from scripts.feature.base.clazz import cls_question


def get_lookup():
    cls_ign_colon = ast.Clazz("IgnoreColon", ["<", ":", ">", "="])
    cls_ign_markup = ast.Clazz("IgnoreMarkup", ["<", "/", ">"])
    # Characters that extend an equal-based operator, following Fira Code's
    # equal arrows: a static colon-equal ligature should not steal the shared
    # `=` from `!=`, `|=`, `<=`, `>=`, `=>`, `=/=` or `=!=`.
    cls_ign_equal = ast.Clazz("IgnoreEqual", ["<", ":", ">", "=", "!", "|", "/"])

    return [
        ast.subst_liga(
            "::",
            ign_prefix=":",
            ign_suffix=":",
        ),
        ast.subst_liga(
            ":::",
            ign_prefix=":",
            ign_suffix=":",
        ),
        ast.subst_liga(
            [cls_question.use(), ast.gly(":")],
            target=ast.gly("?:"),
            desc="?:",
            ign_prefix=cls_question,
            ign_suffix=ast.cls(":", "="),
        ),
        ast.subst_liga(
            [ast.gly(":"), cls_question.use()],
            target=ast.gly(":?"),
            desc=":?",
            ign_prefix=":",
            ign_suffix=ast.cls(cls_question, ">"),
        ),
        ast.subst_liga(
            [ast.gly(":"), cls_question.use(), ast.gly(">")],
            target=ast.gly(":?>"),
            desc=":?>",
            ign_prefix=":",
            ign_suffix=">",
        ),
        ast.cls_states(
            cls_ign_colon,
            cls_ign_markup,
            cls_ign_equal,
        ),
        # Static colon-equal ligatures win over the infinite equal expansion,
        # like the short equal arrows in `equal_arrow`. The dynamic pieces
        # are separate glyphs and can step out of alignment at small ppem
        # when hinted (see #508).
        ast.subst_liga(
            ":=",
            ign_prefix=ast.cls(cls_ign_colon, cls_question),
            ign_suffix=ast.cls("=", ":"),
        ),
        ast.subst_liga(
            "=:",
            ign_prefix=cls_ign_equal,
            ign_suffix=ast.cls("=", ":"),
            extra_rules=[
                ast.ign(["(", cls_question], "=", ":"),
            ],
        ),
        ast.subst_liga(
            ":=:",
            ign_prefix=ast.cls(cls_ign_colon, cls_question),
            ign_suffix=ast.cls(cls_ign_colon, cls_question),
            extra_rules=[
                ast.ign(["(", cls_question], ":", ["=", ":"]),
            ],
        ),
        ast.subst_liga(
            "=:=",
            ign_prefix=cls_ign_equal,
            ign_suffix=cls_ign_equal,
            extra_rules=[
                ast.ign(["(", cls_question], "=", [":", "="]),
            ],
        ),
        ast.subst_liga(
            "::=",
            ign_prefix=":",
            ign_suffix="=",
        ),
        ast.subst_liga(
            ":>:",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls_ign_colon,
        ),
        ast.subst_liga(
            ":<:",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls_ign_colon,
        ),
        ast.subst_liga(
            "<:",
            ign_prefix="<",
            ign_suffix=cls_ign_colon,
        ),
        ast.subst_liga(
            ":>",
            ign_prefix=cls_ign_colon,
            ign_suffix=">",
        ),
        ast.subst_liga(
            ":<",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls_ign_markup,
        ),
        ast.subst_liga(
            ">:",
            ign_prefix=cls_ign_markup,
            ign_suffix=cls_ign_colon,
        ),
        ast.subst_liga(
            "<:<",  # scala / haskell
            ign_prefix="<",
            ign_suffix=cls_ign_markup,
        ),
        ast.subst_liga(
            ">:>",  # scala / haskell
            ign_prefix=cls_ign_markup,
            ign_suffix=">",
        ),
    ]
