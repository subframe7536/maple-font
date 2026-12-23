from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_G


# https://github.com/subframe7536/maple-font/issues/329
def cv05_subst():
    return subst_map(
        GLYPHS_G,
        target_suffix=".cv05",
    )


cv05_name = "Alternative `g` in double story style, no effect in italic style"
cv05_feat_regular = CharacterVariant(
    id=5, desc=cv05_name, content=cv05_subst(), version="7.1", example="g"
)
