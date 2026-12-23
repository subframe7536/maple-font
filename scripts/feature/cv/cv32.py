from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant


def cv32_subst():
    return subst_map(["f", gly("ff")], target_suffix=".cv32")


cv32_name = "Alternative Italic `f` without bottom tail"
cv32_feat_italic = CharacterVariant(
    id=32, desc=cv32_name, content=cv32_subst(), version="7.0", example="f"
)
