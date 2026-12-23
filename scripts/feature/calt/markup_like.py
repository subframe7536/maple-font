from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.glyphs import cls


def get_lookup():
    return [
        subst_liga(
            "<>",
            ign_prefix="<",
            ign_suffix=">",
        ),
        subst_liga(
            "</",
            ign_prefix="<",
            ign_suffix=cls("/", ">"),
        ),
        subst_liga(
            "/>",
            ign_prefix=cls("<", "/"),
            ign_suffix=">",
        ),
        subst_liga(
            "</>",
            ign_prefix="<",
            ign_suffix=">",
        ),
        subst_liga(
            "<+",
            ign_prefix="<",
            ign_suffix=cls("+", ">"),
        ),
        subst_liga(
            "+>",
            ign_prefix=cls("+", "<"),
            ign_suffix=">",
        ),
        subst_liga(
            "<+>",
            ign_prefix="<",
            ign_suffix=">",
        ),
        subst_liga(
            "<*",
            ign_prefix="<",
            ign_suffix=cls("*", ">"),
        ),
        subst_liga(
            "*>",
            ign_prefix=cls("*", "<"),
            ign_suffix=">",
        ),
        subst_liga(
            "<*>",
            ign_prefix="<",
            ign_suffix=">",
        ),
    ]
