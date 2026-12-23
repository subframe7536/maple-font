from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv96_subst():
    return subst_map(
        [
            "“",
            "”",
            "‘",
            "’",
        ],
        target_suffix=".full",
    )


cv96_name = "Full width quotes (`“` / `”` / `‘` / `’`)"
cv96_feat_cn = CharacterVariant(
    id=96, desc=cv96_name, content=cv96_subst(), version="7.0", example="“‘’”"
)
