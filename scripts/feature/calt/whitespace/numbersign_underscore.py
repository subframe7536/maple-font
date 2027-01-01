from scripts.feature.ast.builders import subst, subst_liga
from scripts.feature.ast.glyphs import cls, gly, gly_seq
from scripts.feature.ast.nodes import Lookup
from scripts.feature.base.clazz import cls_question


def get_prefix_lookup():
    return [
        subst_liga(
            [gly("#"), cls_question.use()],
            target=gly("#?"),
            desc="#?",
            ign_prefix="#",
            ign_suffix=cls_question,
        ),
        subst_liga(
            "#=",
            ign_prefix="#",
            ign_suffix="=",
        ),
    ]


def get_lookup():
    start = gly_seq("#", "sta")
    mid = gly_seq("#", "mid")
    end = gly_seq("#", "end")
    return [
        subst_liga(
            "__",
            ign_prefix=cls("_", "#"),
            ign_suffix="_",
        ),
        subst_liga(
            "]#",
            lookup_name=gly("]#", "__BRACKET_BOUNDARY__"),
            ign_prefix="]",
            surround=[(None, cls("(", "{", "["))],
        ),
        subst_liga(
            "#{",
            ign_prefix="#",
            ign_suffix="{",
        ),
        subst_liga(
            "#[",
            ign_prefix="#",
            ign_suffix="[",
        ),
        subst_liga(
            "#(",
            ign_prefix="#",
            ign_suffix="(",
        ),
        subst_liga(
            "#!",
            ign_prefix="#",
            ign_suffix=cls("!", "="),
        ),
        subst_liga(
            "#:",
            ign_prefix="#",
            ign_suffix=cls(":", "="),
        ),
        subst_liga(
            "#_",
            ign_suffix=cls("_", "("),
        ),
        subst_liga(
            "#__",
            ign_suffix="_",
        ),
        subst_liga(
            "#_(",
            ign_suffix="(",
        ),
        subst_liga(
            "]#",
            ign_prefix="]",
            ign_suffix="#",
        ),
        Lookup(
            "infinite_numbersigns",
            "#######",
            [
                subst(cls(start, mid), "#", "#", mid),
                subst(cls(start, mid), "#", None, end),
                subst(None, "#", "#", start),
            ],
        ),
    ]
