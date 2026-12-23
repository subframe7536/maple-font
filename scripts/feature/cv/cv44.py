from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant


def cv44_subst():
    return [
        *subst_map(["f", gly("ff")], target_suffix=".cv44"),
        *subst_map(["f", gly("ff")], source_suffix=".cv32", target_suffix=".cv44"),
    ]


cv44_name = "Alternative Italic `f` with bottom bar"
cv44_feat_italic = CharacterVariant(
    id=44, desc=cv44_name, content=cv44_subst(), version="7.7", example="f"
)
