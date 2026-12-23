from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv11_subst():
    return subst_map(["f"], target_suffix=".cv11")


cv11_name = "Alternative `f` with bottom bar, no effect in italic style"
cv11_feat_regular = CharacterVariant(
    id=11, desc=cv11_name, content=cv11_subst(), version="7.7", example="f"
)
