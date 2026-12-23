from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_I


def cv03_subst():
    return subst_map(
        GLYPHS_I,
        target_suffix=".cv03",
    )


cv03_name = "Alternative `i` without left bottom bar"
cv03_feat_regular = CharacterVariant(
    id=3, desc=cv03_name, content=cv03_subst(), version="7.0", example="i"
)
