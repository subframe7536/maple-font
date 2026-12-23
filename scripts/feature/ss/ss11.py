from scripts.feature.ast.builders import cls_states, subst, subst_liga, subst_map
from scripts.feature.ast.glyphs import SPC, cls, gly
from scripts.feature.ast.nodes import Clazz, Lookup, StylisticSet


def ss11_subst():
    cls_ign_equal = Clazz("SS11IgnoreEqual", [">", "=", ":"])
    ampersand_cv01 = gly("&", ".cv01")
    question_cv62 = gly("?", ".cv62")
    ampersand_cv65 = gly("&", ".cv65")
    return [
        cls_states(cls_ign_equal),
        Lookup(
            "bars_equal",
            "|=",
            subst_map(["|="], target_suffix=".ss11"),
        ),
        subst_liga(
            "||=",
            target=gly("||=", ".ss11"),
            ign_prefix="|",
            ign_suffix="|",
            extra_rules=[subst(SPC, gly("||"), "=", SPC)],
        ),
        subst_liga(
            "/=",
            target=gly("/=", ".ss11"),
            ign_prefix=cls("/", "<"),
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            "//=",
            target=gly("//=", ".ss11"),
            ign_prefix=cls("/", "<"),
            ign_suffix=cls_ign_equal,
            extra_rules=[subst(SPC, gly("//"), "=", SPC)],
        ),
        subst_liga(
            "^=",
            target=gly("^=", ".ss11"),
            ign_prefix="^",
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            "&=",
            target=gly("&=", ".ss11"),
            ign_prefix="&",
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            [ampersand_cv01, "="],
            target=gly("&=", ".cv01.ss11"),
            desc="&= in cv01",
            ign_prefix=ampersand_cv01,
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            [ampersand_cv65, "="],
            target=gly("&=", ".cv65.ss11"),
            desc="&= in cv65",
            ign_prefix=ampersand_cv65,
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            "&&=",
            target=gly("&&=", ".ss11"),
            ign_prefix="&",
            ign_suffix=cls_ign_equal,
            extra_rules=[subst(SPC, gly("&&"), "=", SPC)],
        ),
        subst_liga(
            [ampersand_cv01, ampersand_cv01, "="],
            target=gly("&&=", ".cv01.ss11"),
            desc="&&= in cv01",
            ign_prefix=ampersand_cv01,
            ign_suffix=cls_ign_equal,
            extra_rules=[
                subst(
                    SPC,
                    gly("&&", ".cv01"),
                    "=",
                    SPC,
                )
            ],
        ),
        subst_liga(
            [ampersand_cv65, ampersand_cv65, "="],
            target=gly("&&=", ".cv65.ss11"),
            desc="&&= in cv65",
            ign_prefix=ampersand_cv65,
            ign_suffix=cls_ign_equal,
            extra_rules=[
                subst(
                    SPC,
                    gly("&&", ".cv65"),
                    "=",
                    SPC,
                )
            ],
        ),
        subst_liga(
            "?=",
            target=gly("?=", ".ss11"),
            ign_prefix="?",
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            [question_cv62, "="],
            target=gly("?=", ".cv62.ss11"),
            desc="?= in cv62",
            ign_prefix=question_cv62,
            ign_suffix=cls_ign_equal,
        ),
        subst_liga(
            "??=",
            target=gly("??=", ".ss11"),
            ign_prefix="?",
            ign_suffix=cls_ign_equal,
            extra_rules=[subst(SPC, gly("??"), "=", SPC)],
        ),
        subst_liga(
            [question_cv62, question_cv62, "="],
            target=gly("??=", ".cv62.ss11"),
            desc="??= in cv62",
            ign_prefix=question_cv62,
            ign_suffix=cls_ign_equal,
            extra_rules=[subst(SPC, gly("??", ".cv62"), "=", SPC)],
        ),
    ]


ss11_name = "Equal and extra punctuation ligatures (`|=`, `/=`, `?=`, `&=`, ...)"
ss11_feat = StylisticSet(
    id=11, desc=ss11_name, content=ss11_subst(), version="7.1", example="|="
)
