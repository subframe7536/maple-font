from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


# https://github.com/subframe7536/maple-font/issues/348
def cv62_subst():
    return subst_map(
        ["?", "questiondown", "??", "???", "?:", ":?", ":?>", "?.", ".?", "#?"],
        target_suffix=".cv62",
    )


cv62_name = "Alternative `?` with larger openings"
cv62_feat = CharacterVariant(
    id=62, desc=cv62_name, content=cv62_subst(), version="7.1", example="?"
)
