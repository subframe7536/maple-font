from scripts.feature import ast
from scripts.feature.base.clazz import cls_question
from scripts.feature.calt._infinite_utils import InfiniteOptions


def get_lookup(options: InfiniteOptions):
    cls_ign_colon = ast.Clazz("IgnoreColon", ["<", ":", ">", "="])
    cls_ign_markup = ast.Clazz("IgnoreMarkup", ["<", "/", ">"])
    # Characters that extend an equal-based operator, following Fira Code's
    # equal arrows: a static colon-equal ligature should not steal the shared
    # `=` from `!=`, `|=`, `<=`, `>=`, `=>`, `=/=` or `=!=`.
    cls_ign_equal = ast.Clazz("IgnoreEqual", ["<", ":", ">", "=", "!", "|", "/"])

    # The earlier double/triple-colon lookups leave spacer cells followed by
    # the ligature glyph. Match that exact sequence on the right, not any SPC.
    colon_runs = ("::", ":::") if options.enabled else ()
    colon_ligatures = [ast.gly(run) for run in colon_runs]
    colon_prefix = ast.cls(cls_ign_colon, cls_question, *colon_ligatures)
    equal_prefix = ast.cls(cls_ign_equal, *colon_ligatures) if options.enabled else "="

    def ignore_colon_ligature_suffix(source: str) -> list[ast.Line]:
        return [
            ast.ign(
                None,
                source[0],
                [*source[1:], *([ast.SPC] * (len(run) - 1)), ast.gly(run)],
            )
            for run in colon_runs
        ]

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
            *options.ignore_when_disabled(cls_ign_equal),
        ),
        # Static colon-equal ligatures win over the infinite equal expansion,
        # like the short equal arrows in `equal_arrow`. The dynamic pieces
        # are separate glyphs and can step out of alignment at small ppem
        # when hinted (see #508).
        ast.subst_liga(
            ":=",
            ign_prefix=colon_prefix,
            ign_suffix=ast.cls("=", ":"),
            extra_rules=ignore_colon_ligature_suffix(":="),
        ),
        ast.subst_liga(
            "=:",
            ign_prefix=equal_prefix if options.enabled else cls_ign_colon,
            ign_suffix=ast.cls("=", ":"),
            extra_rules=[
                ast.ign(["(", cls_question], "=", ":"),
                *ignore_colon_ligature_suffix("=:"),
            ],
        ),
        ast.subst_liga(
            ":=:",
            ign_prefix=colon_prefix,
            ign_suffix=ast.cls(cls_ign_colon, cls_question),
            extra_rules=[
                ast.ign(["(", cls_question], ":", ["=", ":"]),
                *ignore_colon_ligature_suffix(":=:"),
            ],
        ),
        ast.subst_liga(
            "=:=",
            ign_prefix=equal_prefix,
            ign_suffix=cls_ign_equal if options.enabled else "=",
            extra_rules=[
                ast.ign(["(", cls_question], "=", [":", "="]),
                *ignore_colon_ligature_suffix("=:="),
            ],
        ),
        options.ignore_when_enabled(
            ast.subst_liga("::=", ign_prefix=":", ign_suffix="="),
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
