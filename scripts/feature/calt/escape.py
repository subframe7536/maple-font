from scripts.feature.ast.builders import cls_states, ign, subst
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import Clazz, Lookup
from scripts.feature.base.clazz import cls_question


def get_lookup():
    escape_cls = Clazz(
        "Escape",
        # Reference: https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Regular_expressions/Character_escape
        [
            "^",
            "$",
            '"',
            "'",
            "`",
            ".",
            "*",
            "+",
            "(",
            ")",
            "[",
            "]",
            "{",
            "}",
            "|",
            "/",
            "\\",
            cls_question,
        ],
    )
    escape_liga = gly("\\", ".liga")
    return [
        # Thin backslash (\\) to better distinguish escape chars
        Lookup(
            "escape",
            "\\\\ \\' \\.",
            [
                cls_states(escape_cls),
                ign(escape_liga, "\\", escape_cls),
                ign(None, "\\", ["%", "%"]),
                subst(None, "\\", escape_cls, escape_liga),
            ],
        )
    ]
