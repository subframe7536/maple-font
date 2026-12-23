from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.glyphs import cls, gly
from scripts.feature.ast.nodes import StylisticSet


def ss10_subst():
    return [
        subst_liga(
            "=~",
            target=gly("=~", ".ss10"),
            ign_prefix=cls("~", "<", ">", ":", "="),
            ign_suffix=cls("~", "=", ">"),
        ),
        subst_liga(
            "!~",
            target=gly("!~", ".ss10"),
            ign_prefix="!",
            ign_suffix=cls("!", "~", "=", ">"),
        ),
    ]


ss10_name = (
    "Approximately equal to and approximately not equal to ligatures (`=~`, `!~`)"
)
ss10_feat = StylisticSet(
    id=10, desc=ss10_name, content=ss10_subst(), version="7.1", example="=~"
)
