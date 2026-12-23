from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv66_subst():
    return [
        subst_map(
            ["||>", "<||", "<|", "|>", "<|>", "|||>", "<|||"],
            target_suffix=".cv66",
        ),
    ]


cv66_name = "Alternative pipe arrows"
cv66_feat = CharacterVariant(
    id=66, desc=cv66_name, content=cv66_subst(), version="7.8", example="|>"
)
