from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.glyphs import cls, gly
from scripts.feature.ast.nodes import StylisticSet


# https://github.com/subframe7536/maple-font/issues/352
def ss09_subst():
    return subst_liga(
        "~=",  # Lua
        target=gly("~=", ".ss09"),
        ign_prefix=cls("~", "<", "="),
        ign_suffix=cls("~", "=", ">", "<", ":"),
    )


ss09_name = "Asciitilde equal as not equal to ligature (`~=`)"
ss09_feat = StylisticSet(
    id=9, desc=ss09_name, content=ss09_subst(), version="7.1", example="~="
)
