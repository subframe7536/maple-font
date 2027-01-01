from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv15_subst():
    return subst_map(["k", "kcommaaccent", "kinferior"], target_suffix=".cv15")


cv15_name = "Alternative `k` with center circle, no effect in italic style"
cv15_feat_regular = CharacterVariant(
    id=15, desc=cv15_name, content=cv15_subst(), version="8.1", example="k"
)
