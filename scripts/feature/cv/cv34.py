from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv34_subst():
    return subst_map(["k", "kcommaaccent"], target_suffix=".cv34")


cv34_name = "Alternative Italic `k` without center circle"
cv34_feat_italic = CharacterVariant(
    id=34, desc=cv34_name, content=cv34_subst(), version="7.0", example="k"
)
