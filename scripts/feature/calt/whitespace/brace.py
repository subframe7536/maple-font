from scripts.feature.ast.builders import ign, subst, subst_liga
from scripts.feature.ast.glyphs import cls, gly, gly_seq
from scripts.feature.ast.nodes import Lookup


def get_lookup():
    left_start = gly_seq("{", "sta")
    left_end = gly_seq("{", "end")
    right_start = gly_seq("}", "sta")
    right_end = gly_seq("}", "end")
    return [
        Lookup(
            gly("{{"),
            "{{",
            [
                ign("{", "{", "{"),
                ign(None, "{", ["{", cls("{", "!")]),
                ign(None, "{", ["{", "-", "-"]),
                subst(None, "{", "{", left_start),
                subst(left_start, "{", None, left_end),
            ],
        ),
        Lookup(
            gly("}}"),
            "}}",
            [
                ign(cls("!", "}", "-"), "}", "}"),
                ign(None, "}", ["}", "}"]),
                subst(None, "}", "}", right_start),
                subst(right_start, "}", None, right_end),
            ],
        ),
        subst_liga(
            "{|",
            ign_prefix="{",
            ign_suffix=cls("|", "}"),
        ),
        subst_liga(
            "|}",
            ign_prefix=cls("{", "|"),
            ign_suffix="}",
        ),
        subst_liga(
            "{{--",
            ign_prefix="{",
            ign_suffix="-",
        ),
        subst_liga(
            "{{!--",
            ign_prefix="{",
            ign_suffix="-",
        ),
        subst_liga(
            "--}}",
            ign_prefix="-",
            ign_suffix="}",
        ),
    ]
