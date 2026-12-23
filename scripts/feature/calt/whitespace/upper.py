from scripts.feature.ast.builders import subst
from scripts.feature.ast.glyphs import cls, gly
from scripts.feature.ast.nodes import Lookup
from scripts.feature.base.clazz import cls_digit, cls_uppercase


def get_lookup():
    dbls = "germandbls"
    dbls_calt = f"{dbls}.calt"
    return [
        Lookup(
            "uppercase_colon",
            None,
            [
                subst(
                    cls(cls_digit, cls_uppercase),
                    ":",
                    cls(cls_digit, cls_uppercase),
                    gly(":", ".case"),
                )
            ],
        ),
        Lookup(
            "uppercase_sharp_s",
            None,
            [
                subst([cls_uppercase, cls_uppercase], dbls, None, dbls_calt),
                subst(None, dbls, cls_uppercase, dbls_calt),
            ],
        ),
    ]
