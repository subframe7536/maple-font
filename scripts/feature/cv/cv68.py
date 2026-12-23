from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv68_subst():
    return subst_map(["==="], target_suffix=".cv68")


cv68_name = "Alternative `===` with 2 bars"
cv68_feat = CharacterVariant(
    id=68, desc=cv68_name, content=cv68_subst(), version="8.0", example="==="
)
