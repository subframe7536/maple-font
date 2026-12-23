from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv64_subst():
    return [
        subst_map(
            ["<=", ">="],
            target_suffix=".cv64",
        ),
    ]


cv64_name = "Alternative `<=` and `>=` with horizen bottom bar"
cv64_feat = CharacterVariant(
    id=64, desc=cv64_name, content=cv64_subst(), version="7.3", example="<="
)
