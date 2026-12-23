from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly_seq
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.calt._infinite_utils import InfiniteOptions

_DEFAULT_INFINITE_OPTIONS = InfiniteOptions()

sfx = ".cv01"


def cv01_subst(options: InfiniteOptions):
    return [
        subst_map(
            "$",
            target_suffix=sfx,
        ),
        subst_map(
            "%",
            target_suffix=sfx,
        ),
        subst_map(
            ["&", "&&", "&&&"],
            target_suffix=sfx,
        ),
        subst_map(
            ["@", "~@"],
            target_suffix=sfx,
        ),
        subst_map(
            ["Q", "Q.bg"],
            target_suffix=sfx,
        ),
        subst_map(
            [
                "<=<",
                ">=>",
                "<!--",
                "<#--",
                "xml_empty_comment.liga",  # <!---->
                "=>",
                "<==",
                "==>",
                "<=>",
                "<==>",
                "<=|",
                "|=>",
                "<-|",
                "|->",
                "<-",
                "->",
                "<--",
                "-->",
                "<-<",
                ">->",
                "<->",
                *options.ignore_when_disabled(
                    gly_seq("<=", "sta"),
                    gly_seq(">=", "end"),
                    gly_seq("<-", "sta"),
                    gly_seq(">-", "end"),
                ),
            ],
            target_suffix=sfx,
        ),
    ]


def cv01_feat(options: InfiniteOptions = _DEFAULT_INFINITE_OPTIONS):
    cv01_desc = "Normalize special symbols (`@ $ & % Q => ->`)"
    return CharacterVariant(
        id=1, desc=cv01_desc, content=cv01_subst(options), version="7.0", example="@$&"
    )
