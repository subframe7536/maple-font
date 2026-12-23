from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_G


# https://github.com/subframe7536/maple-font/issues/329
def cv38_subst():
    return subst_map(
        GLYPHS_G,
        target_suffix=".cv38",
    )


cv38_name = "Alternative italic `g` in double story style"
cv38_feat_italic = CharacterVariant(
    id=38, desc=cv38_name, content=cv38_subst(), version="7.1", example="g"
)
