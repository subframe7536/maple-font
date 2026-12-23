from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant


def cv47_subst():
    glyphs = ["f", gly("ff")]
    return [
        *subst_map(glyphs, target_suffix=".cv47"),
        *subst_map(glyphs, source_suffix=".cv32", target_suffix=".cv47"),
        *subst_map(glyphs, source_suffix=".cv44", target_suffix=".cv47"),
    ]


cv47_name = "Alternative italic `f` in curly style"
cv47_feat_italic = CharacterVariant(
    id=47, desc=cv47_name, content=cv47_subst(), version="8.0", example="f"
)
