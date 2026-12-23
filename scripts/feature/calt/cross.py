from scripts.feature.ast.builders import subst
from scripts.feature.ast.glyphs import cls
from scripts.feature.ast.nodes import Clazz, Lookup
from scripts.feature.base.clazz import cls_digit, cls_zero


def get_lookup(cls_hex_letter: Clazz):
    return [
        # Upper x for HEX numbers and width-height expression
        Lookup(
            "cross",
            "0xA12 0x56 1920x1080",
            [
                subst(cls_zero, "x", cls(cls_digit, cls_hex_letter), "multiply"),
                subst(cls_digit, "x", cls_digit, "multiply"),
            ],
        )
    ]
