from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_J_UPPER


# https://github.com/subframe7536/maple-font/issues/324
def cv07_subst():
    return [
        subst_map(
            GLYPHS_J_UPPER,
            target_suffix=".cv07",
        ),
    ]


cv07_name = "Alternative `J` without top bar, no effect in italic style"
cv07_feat_regular = CharacterVariant(
    id=7, desc=cv07_name, content=cv07_subst(), version="7.1", example="J"
)
