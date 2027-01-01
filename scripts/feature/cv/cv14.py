from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv14_subst():
    return [
        *subst_map(["f"], target_suffix=".cv14"),
        *subst_map(["f"], source_suffix=".cv11", target_suffix=".cv14"),
    ]


cv14_name = "Alternative `f` with bottom tail, no effect in italic style"
cv14_feat_regular = CharacterVariant(
    id=14, desc=cv14_name, content=cv14_subst(), version="8.1", example="f"
)
