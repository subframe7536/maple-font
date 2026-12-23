from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv97_subst():
    return subst_map(
        "…",
        target_suffix=".full",
    )


cv97_name = "Full width ellipsis (`…`)"
cv97_feat_cn = CharacterVariant(
    id=97, desc=cv97_name, content=cv97_subst(), version="7.0", example="……"
)
