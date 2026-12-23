from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_A


def cv02_subst():
    return subst_map(
        GLYPHS_A,
        target_suffix=".cv02",
    )


cv02_name = "Alternative `a` with top arm, no effect in italic style"
cv02_feat_regular = CharacterVariant(
    id=2, desc=cv02_name, content=cv02_subst(), version="7.0", example="a"
)
