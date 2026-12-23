from scripts.feature.ast.builders import subst, subst_liga
from scripts.feature.ast.glyphs import cls, gly_seq
from scripts.feature.ast.nodes import Lookup


def get_lookup():
    start = gly_seq("~", "sta")
    mid = gly_seq("~", "mid")
    end = gly_seq("~", "end")
    return [
        subst_liga(
            "<~",
            ign_prefix="<",
            ign_suffix=cls("~", ">"),
        ),
        subst_liga(
            "~>",
            ign_prefix=cls("~", "<"),
            ign_suffix=">",
        ),
        subst_liga(
            "~~",
            ign_prefix=cls("~", "<"),
            ign_suffix=cls("~", ">"),
        ),
        subst_liga(
            "<~>",
            ign_prefix="<",
            ign_suffix=">",
        ),
        subst_liga(
            "<~~",
            ign_prefix="<",
            ign_suffix=cls("~", ">"),
        ),
        subst_liga(
            "~~>",
            ign_prefix=cls("~", "<"),
            ign_suffix=">",
        ),
        subst_liga(
            "-~",
            ign_prefix="-",
            ign_suffix="~",
        ),
        subst_liga(
            "~-",
            ign_prefix="~",
            ign_suffix="-",
        ),
        subst_liga(
            "~@",  # Cloujure
            ign_prefix="~",
            ign_suffix="@",
        ),
        Lookup(
            "infinite_asciitilde",
            "~~~~~~~",
            [
                subst(cls(start, mid), "~", "~", mid),
                subst(cls(start, mid), "~", None, end),
                subst(None, "~", "~", start),
            ],
        ),
    ]
