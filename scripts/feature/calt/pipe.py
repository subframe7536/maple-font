from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.glyphs import cls, gly
from scripts.feature.base.clazz import cls_comma


def get_equal_boundary_lookup():
    # Match right-facing pipe operators before a following equal-based arrow
    # can consume their head. Other pipe contexts keep their existing order.
    return [
        subst_liga(
            operator,
            lookup_name=gly(operator, "__EQUAL_BOUNDARY__"),
            ign_prefix=prefix,
            surround=[(None, "=")],
        )
        for operator, prefix in (
            ("|||>", "|"),
            ("||>", cls("-", "<")),
            ("|>", cls("-", "<", "|")),
            ("<|>", "<"),
        )
    ]


def get_lookup():
    return [
        subst_liga(
            "<|||",
            ign_prefix="<",
            ign_suffix=cls("|", ">"),
        ),
        subst_liga(
            "|||>",
            ign_prefix="|",
            ign_suffix=">",
        ),
        subst_liga(
            "<||",
            ign_prefix="<",
            ign_suffix=cls("|", ">"),
        ),
        subst_liga(
            "||>",
            ign_prefix=cls("-", "<"),
            ign_suffix=">",
        ),
        subst_liga(
            "<|",
            ign_prefix="<",
            ign_suffix=cls("|", ">"),
        ),
        subst_liga(
            "|>",
            ign_prefix=cls("-", "<", "|"),
            ign_suffix=cls(">", "="),
        ),
        subst_liga(
            "<|>",
            ign_prefix="<",
            ign_suffix=">",
        ),
        subst_liga(
            "_|_",
            ign_prefix=cls("_", "[", cls_comma),
            ign_suffix="_",
        ),
    ]
