from scripts.feature.ast.builders import cls_states, ign, subst_liga
from scripts.feature.ast.glyphs import SPC, cls, gly
from scripts.feature.ast.nodes import Clazz, Line
from scripts.feature.base.clazz import cls_question
from scripts.feature.calt._infinite_utils import InfiniteOptions


def get_lookup(options: InfiniteOptions):
    cls_ign_colon = Clazz("IgnoreColon", ["<", ":", ">", "="])
    cls_ign_markup = Clazz("IgnoreMarkup", ["<", "/", ">"])
    # Protect arrow heads at the boundary of an earlier colon lookup.
    arrow_strokes = ["=", "-", "|", "~", "*", "+"]
    cls_ign_arrow = Clazz("IgnoreColonArrow", [cls_ign_markup, *arrow_strokes])
    # Characters that extend an equal-based operator, following Fira Code's
    # equal arrows: a static colon-equal ligature should not steal the shared
    # `=` from `!=`, `|=`, `<=`, `>=`, `=>`, `=/=` or `=!=`.
    cls_ign_equal = Clazz("IgnoreEqual", ["<", ":", ">", "=", "!", "|", "/"])

    # The earlier double/triple-colon lookups leave spacer cells followed by
    # the ligature glyph. Match that exact sequence on the right, not any SPC.
    colon_runs = ("::", ":::") if options.enabled else ()
    colon_ligatures = [gly(run) for run in colon_runs]
    colon_prefix = cls(cls_ign_colon, cls_question, *colon_ligatures)
    equal_prefix = cls(cls_ign_equal, *colon_ligatures) if options.enabled else "="

    def ignore_colon_ligature_suffix(source: str) -> list[Line]:
        return [
            ign(
                None,
                source[0],
                [*source[1:], *([SPC] * (len(run) - 1)), gly(run)],
            )
            for run in colon_runs
        ]

    return [
        subst_liga(
            "::",
            ign_prefix=":",
            ign_suffix=":",
        ),
        subst_liga(
            ":::",
            ign_prefix=":",
            ign_suffix=":",
        ),
        subst_liga(
            [cls_question.use(), gly(":")],
            target=gly("?:"),
            desc="?:",
            ign_prefix=cls_question,
            ign_suffix=cls(":", "="),
        ),
        subst_liga(
            [gly(":"), cls_question.use()],
            target=gly(":?"),
            desc=":?",
            ign_prefix=":",
            ign_suffix=cls(cls_question, ">"),
        ),
        subst_liga(
            [gly(":"), cls_question.use(), gly(">")],
            target=gly(":?>"),
            desc=":?>",
            ign_prefix=":",
            ign_suffix=">",
        ),
        cls_states(
            cls_ign_colon,
            cls_ign_markup,
            cls_ign_arrow,
            *options.ignore_when_disabled(cls_ign_equal),
        ),
        # Static colon-equal ligatures win over the infinite equal expansion,
        # like the short equal arrows in `equal_arrow`. The dynamic pieces
        # are separate glyphs and can step out of alignment at small ppem
        # when hinted (see #508).
        subst_liga(
            ":=",
            ign_prefix=colon_prefix,
            ign_suffix=cls("=", ":"),
            extra_rules=ignore_colon_ligature_suffix(":="),
        ),
        subst_liga(
            "=:",
            ign_prefix=equal_prefix if options.enabled else cls_ign_colon,
            ign_suffix=cls("=", ":"),
            extra_rules=[
                ign(["(", cls_question], "=", ":"),
                *ignore_colon_ligature_suffix("=:"),
            ],
        ),
        subst_liga(
            ":=:",
            ign_prefix=colon_prefix,
            ign_suffix=cls(cls_ign_colon, cls_question),
            extra_rules=[
                ign(["(", cls_question], ":", ["=", ":"]),
                *ignore_colon_ligature_suffix(":=:"),
            ],
        ),
        subst_liga(
            "=:=",
            ign_prefix=equal_prefix,
            ign_suffix=cls_ign_equal if options.enabled else "=",
            extra_rules=[
                ign(["(", cls_question], "=", [":", "="]),
                *ignore_colon_ligature_suffix("=:="),
            ],
        ),
        options.ignore_when_enabled(
            subst_liga("::=", ign_prefix=":", ign_suffix="="),
        ),
        subst_liga(
            ":>:",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls_ign_colon,
        ),
        subst_liga(
            ":<:",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls_ign_colon,
        ),
        subst_liga(
            "<:",
            ign_prefix="<",
            ign_suffix=cls_ign_colon,
            extra_rules=[ign([".", "."], "<", ":")],
        ),
        subst_liga(
            ":>",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls(">", "="),
            extra_rules=[ign(None, ":", [">", "-", cls("-", ">", "|")])],
        ),
        subst_liga(
            ":<",
            ign_prefix=cls_ign_colon,
            ign_suffix=cls_ign_arrow,
            extra_rules=[ign(None, ":", ["<", cls("!", "#"), "-", "-"])],
        ),
        subst_liga(
            ">:",
            ign_prefix=cls_ign_arrow,
            ign_suffix=cls_ign_colon,
        ),
        subst_liga(
            "<:<",  # scala / haskell
            ign_prefix="<",
            ign_suffix=cls_ign_arrow,
            extra_rules=[
                ign([".", "."], "<", [":", "<"]),
                ign(None, "<", [":", "<", cls("!", "#"), "-", "-"]),
            ],
        ),
        subst_liga(
            ">:>",  # scala / haskell
            ign_prefix=cls_ign_arrow,
            ign_suffix=cls(">", "="),
            extra_rules=[ign(None, ">", [":", ">", "-", cls("-", ">", "|")])],
        ),
    ]
