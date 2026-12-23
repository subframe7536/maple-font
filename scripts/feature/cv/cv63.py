from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv63_subst():
    return [
        subst_map(
            "<=",
            target_suffix=".cv63",
        ),
    ]


cv63_name = "Alternative `<=` in arrow style"
cv63_feat = CharacterVariant(
    id=63, desc=cv63_name, content=cv63_subst(), version="7.1", example="<="
)
