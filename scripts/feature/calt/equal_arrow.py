from scripts.feature.ast.builders import ign, subst, subst_liga
from scripts.feature.ast.glyphs import SPC, cls, gly, gly_seq
from scripts.feature.ast.nodes import Clazz, Lookup
from scripts.feature.base.clazz import cls_question
from scripts.feature.calt._infinite_utils import InfiniteOptions, infinite_rules


# Inspired by Fira Code, source:
# https://github.com/tonsky/FiraCode/blob/master/features/calt/equal_arrows.fea
def infinite_equals(options: InfiniteOptions):
    if not options.enabled:
        return None

    eq_start = gly_seq("=", "sta")
    eq_middle = gly_seq("=", "mid")
    eq_end = gly_seq("=", "end")
    cls_start = Clazz("EqualStart", [eq_start, eq_middle])
    colon_case = gly(":", ".case", True)

    return Lookup(
        "infinite_equal",
        "<=> <==> <== ==> => <=| |=> =<= =>= ======= := =: :=: =:=",
        [
            cls_start.state(),
            ign(None, "!", ["=", "="]),
            ign("|", "|", "="),
            ign("=", "|", "|"),
            ign(["(", cls_question], "<", "="),
            ign(["(", cls_question, "<"], "=", cls("<", ">", "|", "=")),
            ign(["(", cls_question, "<"], "=", ["=", cls("<", ">", "|")]),
            # Disable >=</
            ign(None, ">", ["=", SPC, gly("</")]),
            ign(None, ">", ["=", "<", "/"]),
            # Disable >==</
            ign(None, ">", ["=", "=", SPC, gly("</")]),
            ign(None, ">", ["=", "=", "<", "/"]),
            # Disable >===</
            ign(None, ">", ["=", "=", "=", SPC, gly("</")]),
            ign(None, ">", ["=", "=", "=", "<", "/"]),
            ign(">", "=", ["=", "=", SPC, gly("</")]),
            ign(">", "=", ["=", "=", "<", "/"]),
            ign([">", "="], "=", ["=", SPC, gly("</")]),
            ign([">", "="], "=", ["=", "<", "/"]),
            # Disable >=<
            subst(cls_start, ">", ["=", "<"], gly_seq(">=", "mid")),
            subst(None, ">", ["=", "<", "="], gly_seq(">=", "sta")),
            ign(None, ">", ["=", "<"]),
            *infinite_rules(
                glyph="=",
                cls_start=cls_start,
                symbols=["<", ">", "|"],
                extra_rules=[
                    # Colon support
                    ign(":", ":", "="),
                    ign(eq_end, ":", ":"),
                    subst(None, ":", "=", colon_case),
                    subst(cls(["=", eq_end]), ":", None, colon_case),
                    # Disable =<
                    subst(None, "=", ["<", "="], eq_start),
                    ign(None, "=", "<"),
                ],
            ),
        ],
    )


def get_lookup(cls_var: Clazz, options: InfiniteOptions):
    return [
        subst_liga(
            "<=>",
            ign_prefix=cls("<", "="),
            ign_suffix=cls(">", "="),
            extra_rules=[
                ign(["(", cls_question], "<", ["=", ">"]),
            ],
        ),
        subst_liga(
            "<==>",
            ign_prefix=cls("<", "="),
            ign_suffix=cls(">", "="),
            extra_rules=[
                ign(["(", cls_question], "<", ["=", "=", ">"]),
            ],
        ),
        subst_liga(
            ">=",
            ign_prefix=cls(">", "=", "|"),
            ign_suffix=cls("<", ">", "=", "!", SPC),
        ),
        subst_liga(
            "<=",
            ign_prefix=cls("<", "="),
            ign_suffix=cls("<", ">", "=", "!", "|", SPC),
            extra_rules=[
                ign(["(", cls_question], "<", "="),
            ],
        ),
        subst_liga(
            "<==",
            ign_prefix=cls("<", "="),
            ign_suffix=cls("=", ">", "<", "|")
            if options.enabled
            else cls("=", ">", "<"),
            extra_rules=[
                ign(["(", cls_question], "<", ["=", "="]),
            ],
        ),
        subst_liga(
            "==>",
            ign_prefix=cls("[", "=", ">", "<", "|", "!")
            if options.enabled
            else cls("[", "=", ">", "<", "!"),
            ign_suffix=cls(">", "="),
            extra_rules=[
                ign(["(", cls_question, "<"], "=", ["=", ">"]),
                ign(["(", cls_question], "=", ["=", ">"]),
            ],
        ),
        subst_liga(
            "=>",
            ign_prefix=cls("[", "=", ">", "|", "!"),
            ign_suffix=cls("=", ">"),
            extra_rules=[
                ign(["(", cls_question, "<"], "=", ">"),
                ign(["(", cls_question], "=", ">"),
            ],
        ),
        subst_liga(
            "<=<",
            ign_prefix=cls("<", "="),
            # `cls_var` is used to prevent confliction in Swift operator overload
            #
            # ```swift
            # public func <=<V: Value>(lhs: Expression<V>, rhs: Expression<V>) -> Expression<Bool> where V.Datatype: Comparable
            # ```
            ign_suffix=cls("<", "=", cls_var),
            extra_rules=[
                ign(["(", cls_question], "<", ["=", "<"]),
            ],
        ),
        subst_liga(
            ">=>",
            ign_prefix=cls(">", "="),
            ign_suffix=cls(">", "="),
        ),
        subst_liga(
            "<=|",
            ign_prefix="<",
            ign_suffix=cls("<", ">", "=", "|"),
            extra_rules=[
                ign(["(", cls_question], "<", ["=", "|"]),
            ],
        ),
        subst_liga(
            "|=>",
            ign_prefix=cls("<", ">", "=", "|"),
            ign_suffix=">",
        ),
        subst_liga(
            "==",
            ign_prefix=cls(":", "=", "!", "<", ">", "|"),
            ign_suffix=cls(":", "=", "<", ">", "|"),
            extra_rules=[
                ign(["(", cls_question], "=", "="),
                ign(["(", cls_question, "<"], "=", "="),
            ],
        ),
        subst_liga(
            "===",
            ign_prefix=cls("=", "<", ">", "|", ":", SPC),
            ign_suffix=cls("=", "<", ">", "|", ":", SPC),
            extra_rules=[
                ign(["(", cls_question], "=", ["=", "="]),
                ign(["(", cls_question, "<"], "=", ["=", "="]),
            ],
        ),
        options.ignore_when_disabled(
            subst_liga(
                "===",
                lookup_name=gly("===", "__ALT__"),
                desc=">===</",
                surround=[
                    (">", [SPC, gly("</")]),
                    (">", ["<", "/"]),
                ],
            )
        ),
        subst_liga(
            "!=",
            ign_prefix=cls("!", "="),
            ign_suffix="=",
            extra_rules=[
                ign(["(", cls_question], "!", "="),
                ign(["(", cls_question, "<"], "!", "="),
            ],
        ),
        subst_liga(
            "!==",
            ign_prefix=cls("!", "="),
            ign_suffix=cls("!", "="),
            extra_rules=[
                ign(["(", cls_question], "!", ["=", "="]),
                ign(["(", cls_question, "<"], "!", ["=", "="]),
            ],
        ),
        subst_liga(
            "=/=",
            ign_prefix="=",
            ign_suffix="=",
            extra_rules=[
                ign(["(", cls_question], "=", ["/", "="]),
                ign(["(", cls_question, "<"], "=", ["/", "="]),
            ],
        ),
        subst_liga(
            "=!=",
            ign_prefix="=",
            ign_suffix="=",
            extra_rules=[
                ign(["(", cls_question], "=", ["!", "="]),
                ign(["(", cls_question, "<"], "=", ["!", "="]),
            ],
        ),
        subst_liga(
            "=<=",
            ign_prefix=cls("=", ">", "<", "|"),
            ign_suffix=cls("=", "<", ">"),
            extra_rules=[
                ign(["(", cls_question], "=", [">", "="]),
            ],
        ),
        subst_liga(
            "=>=",
            ign_prefix=cls("=", ">", "<", "|"),
            ign_suffix=cls("=", "<", ">", "|"),
            extra_rules=[
                ign(["(", cls_question], "=", [">", "="]),
            ],
        ),
        subst_liga(
            "|=",
            ign_prefix=cls("|", "="),
            ign_suffix=cls(">", "|", "="),
        ),
        infinite_equals(options),
    ]
