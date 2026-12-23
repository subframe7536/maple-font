from scripts.feature.ast.builders import ign, subst, subst_liga
from scripts.feature.ast.glyphs import SPC, cls, gly
from scripts.feature.ast.nodes import StylisticSet
from scripts.feature.base.clazz import cls_question


def ss08_subst():
    return [
        subst_liga(
            "<<-",
            target=gly("<<-", ".ss08"),
            ign_prefix=cls("<", "-"),
            ign_suffix=cls("<", ">", "-"),
            extra_rules=[
                subst(SPC, gly("<<"), "-", SPC),
            ],
        ),
        subst_liga(
            ">>-",
            target=gly(">>-", ".ss08"),
            ign_prefix=cls(">", "-"),
            ign_suffix=cls("-", ">", "<"),
            extra_rules=[
                subst(SPC, gly(">>"), "-", SPC),
            ],
        ),
        subst_liga(
            "<<=",
            target=gly("<<=", ".ss08"),
            ign_prefix=cls("=", "<"),
            ign_suffix=cls("=", ">", "<"),
            extra_rules=[
                subst(SPC, gly("<<"), "=", SPC),
            ],
        ),
        subst_liga(
            ">>=",
            target=gly(">>=", ".ss08"),
            ign_prefix=cls(">", "="),
            ign_suffix=cls("=", ">", "<"),
            extra_rules=[
                subst(SPC, gly(">>"), "=", SPC),
            ],
        ),
        subst_liga(
            "-<<",
            target=gly("-<<", ".ss08"),
            ign_prefix=cls("-", "<", ">"),
            ign_suffix=cls("<", "-"),
            extra_rules=[
                subst(
                    [SPC, SPC],
                    gly("<<"),
                    None,
                    gly("-<<", ".ss08"),
                ),
                subst(None, "-", [SPC, gly("<<")], SPC),
            ],
        ),
        subst_liga(
            "->>",
            target=gly("->>", ".ss08"),
            ign_prefix=cls("-", ">", "<"),
            ign_suffix=cls(">", "-"),
            extra_rules=[
                subst(
                    [SPC, SPC],
                    gly(">>"),
                    None,
                    gly("->>", ".ss08"),
                ),
                subst(None, "-", [SPC, gly(">>")], SPC),
            ],
        ),
        subst_liga(
            "=<<",
            target=gly("=<<", ".ss08"),
            ign_prefix=cls("=", "<", ">"),
            ign_suffix=cls("<", "="),
            extra_rules=[
                ign(["(", cls_question], "=", ["<", "<"]),
                subst(
                    [SPC, SPC],
                    gly("<<"),
                    None,
                    gly("=<<", ".ss08"),
                ),
                subst(None, "=", [SPC, gly("<<")], SPC),
            ],
        ),
        subst_liga(
            "=>>",
            target=gly("=>>", ".ss08"),
            ign_prefix=cls("=", ">", "<"),
            ign_suffix=cls(">", "="),
            extra_rules=[
                ign(["(", cls_question], "=", [">", ">"]),
                subst(
                    [SPC, SPC],
                    gly(">>"),
                    None,
                    gly("=>>", ".ss08"),
                ),
                subst(None, "=", [SPC, gly(">>")], SPC),
            ],
        ),
    ]


ss08_name = (
    "Double headed arrows and reverse arrows ligatures (`>>=`, `-<<`, `->>`, `>>-` ...)"
)
ss08_feat = StylisticSet(
    id=8, desc=ss08_name, content=ss08_subst(), version="7.0", example=">>="
)
