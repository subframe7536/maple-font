from scripts.feature.ast.builders import ign, subst, subst_liga
from scripts.feature.ast.glyphs import SPC, cls, gly, gly_seq
from scripts.feature.ast.nodes import Clazz, Lookup
from scripts.feature.base.clazz import cls_digit, cls_question
from scripts.feature.calt._infinite_utils import InfiniteOptions, infinite_rules


# Inspired by Fira Code, source:
# https://github.com/tonsky/FiraCode/blob/master/features/calt/hyphen_arrows.fea
def infinite_hyphens(cls_var: Clazz, options: InfiniteOptions):
    if not options.enabled:
        return None

    hy_start = gly_seq("-", "sta")
    hy_middle = gly_seq("-", "mid")
    ghy_start = gly_seq(">-", "sta")
    ghy_middle = gly_seq(">-", "mid")
    cls_start = Clazz("HyphenStart", [hy_start, hy_middle])

    return Lookup(
        "infinite_hyphen",
        "<-> <--> -> <- --> <-- >-> <-< |-> <-| ------- >-- --<",
        [
            cls_start.state(),
            ign(None, "<", [cls("!", "#"), "-", "-"]),
            ign(cls("|", "+"), "|", "-"),
            ign(None, "|", ["-", "-", cls_var]),
            ign("|", "-", ["-", cls_var]),
            ign(None, "|", ["-", "-", "<", cls_var]),
            ign("|", "-", ["-", "<", cls_var]),
            ign("-", "|", "|"),
            ign("-", "-", "|"),
            ign(["(", cls_question, "<", "!"], "-", "-"),
            ign(None, "<", ["-", cls("+", "/", cls_digit)]),
            ign(None, "-", ["<", "/"]),
            # # Disable >-</
            # ast.ign(None, ">", ["-", ast.cls(ast.SPC, ">")]),
            # ast.ign(None, ">", ["-", "<", "/"]),
            # Disable >--</
            ign(None, ">", ["-", "-", SPC, gly("</")]),
            ign(None, ">", ["-", "-", "<", "/"]),
            ign(">", "-", ["-", SPC, gly("</")]),
            ign(">", "-", ["-", "<", "/"]),
            # Disable >---</
            ign(None, ">", ["-", "-", "-", SPC, gly("</")]),
            ign(None, ">", ["-", "-", "-", "<", "/"]),
            ign(">", "-", ["-", "-", SPC, gly("</")]),
            ign(">", "-", ["-", "-", "<", "/"]),
            ign([">", "-"], "-", ["-", SPC, gly("</")]),
            ign([">", "-"], "-", ["-", "<", "/"]),
            # Disable >-
            subst(cls_start, ">", "-", ghy_middle),
            subst(None, ">", ["-", cls("-", "|", ">")], ghy_start),
            subst(None, ">", ["-", "<", "-"], ghy_start),
            ign(None, ">", "-"),
            # Disable -<
            subst(
                cls(
                    ghy_middle,
                    gly_seq("<-", "sta"),
                    gly_seq("<-", "mid"),
                    gly_seq("|-", "sta"),
                    gly_seq("|-", "mid"),
                    ghy_start,
                    cls_start,
                ),
                "-",
                "<",
                hy_middle,
            ),
            subst(None, "-", ["<", "-"], hy_start),
            ign(None, "-", "<"),
            # Disable >-<
            subst(None, ">", ["-", "<", "-"], ghy_start),
            subst("-", ">", ["-", "<"], ghy_middle),
            ign(None, ">", ["-", "<"]),
            *infinite_rules(glyph="-", cls_start=cls_start, symbols=["<", ">", "|"]),
        ],
    )


def get_lookup(cls_var: Clazz, options: InfiniteOptions):
    return [
        subst_liga(
            "--",
            ign_prefix=cls("<", ">", "-", "|"),
            ign_suffix=cls("<", ">", "-", "|"),
            extra_rules=[
                ign(["<", cls("#", "!")], "-", "-"),
                ign(
                    ["(", cls_question, "<", "!"],
                    "-",
                    "-",
                ),
            ],
            surround=[
                (None, None),
                ("|", [cls_var]),
                ("|", ["<", cls_var]),
            ],
        ),
        subst_liga(
            "--",
            lookup_name=gly("--", "__REGEX__"),
            extra_rules=[ign(cls("<", ">", "-", "!"), "-", ["-", "<"])],
            surround=[
                ("|", [cls_var]),
                (None, ["<", cls_var]),
            ],
        ),
        options.ignore_when_disabled(
            subst_liga(
                "--",
                lookup_name=gly("--", "__ALT__"),
                desc=">--</",
                surround=[
                    (">", [SPC, gly("</")]),
                    (">", ["<", "/"]),
                ],
            )
        ),
        subst_liga(
            "---",
            ign_prefix=cls("<", ">", "-", "|", SPC),
            ign_suffix=cls("<", ">", "-", "|", SPC),
            extra_rules=[
                ign("<", "-", ["-", "-", ">"]),
            ],
        ),
        options.ignore_when_disabled(
            subst_liga(
                "---",
                lookup_name=gly("---", "__ALT__"),
                desc=">---</",
                surround=[
                    (">", [SPC, gly("</")]),
                    (">", ["<", "/"]),
                ],
            )
        ),
        subst_liga(
            "<!--",
            ign_prefix="<",
            ign_suffix="-",
            extra_rules=[
                ign(["(", cls_question], "<", ["!", "-", "-"]),
            ],
        ),
        subst_liga(
            "<#--",
            ign_prefix="<",
            ign_suffix="-",
        ),
        subst_liga("<!---->", target="xml_empty_comment.liga"),
        subst_liga(
            "<->",
            ign_prefix=cls("<", "-"),
            ign_suffix=cls(">", "-"),
        ),
        subst_liga(
            "->",
            ign_prefix=cls("-", "<", ">", "|", "+"),
            ign_suffix=cls(">", "-"),
        ),
        subst_liga(
            "<-",
            ign_prefix=cls("<", "-"),
            ign_suffix=cls("-", "<", ">", "|", "+", "/", cls_digit),
        ),
        subst_liga(
            "-->",
            ign_prefix=cls("-", "<", ">", "|"),
            ign_suffix=cls(">", "-"),
        ),
        subst_liga(
            "<--",
            ign_prefix=cls("<", "|"),
            ign_suffix=cls("-", "<", ">", "|"),
        ),
        subst_liga(
            "<-<",
            ign_prefix=cls("<", "|", "-"),
            ign_suffix=cls("<", "|", "-"),
        ),
        subst_liga(
            ">->",
            ign_prefix=cls(">", "|", "-"),
            ign_suffix=cls(">", "|", "-"),
        ),
        subst_liga(
            "<-|",
            ign_prefix=cls("<", "-"),
            ign_suffix=cls("|", "-"),
        ),
        subst_liga(
            "|->",
            ign_prefix=cls("|", "-"),
            ign_suffix=cls(">", "-"),
        ),
        infinite_hyphens(cls_var, options),
    ]
