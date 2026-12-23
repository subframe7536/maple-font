from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import CharacterVariant


def cv65_subst():
    glyphs = ["&", "&&", "&&&"]
    return [
        subst_map(
            glyphs,
            target_suffix=".cv65",
        ),
        subst_map(
            glyphs,
            source_suffix=".cv01",
            target_suffix=".cv65",
        ),
    ]


cv65_name = "Alternative `&` in handwriting style"
cv65_feat = CharacterVariant(
    id=65, desc=cv65_name, content=cv65_subst(), version="7.3", example="&"
)
