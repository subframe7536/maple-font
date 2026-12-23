from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_A


def cv31_subst():
    return [
        subst_map(
            [
                *GLYPHS_A,
                # Ligature variants
                gly("al"),
                gly("all"),
            ],
            target_suffix=".cv31",
        ),
        subst_map(
            [
                gly("al"),
                gly("all"),
            ],
            source_suffix=".cv46",
            target_suffix=".cv31.cv46",
        ),
    ]


cv31_name = "Alternative italic `a` with top arm"
cv31_feat_italic = CharacterVariant(
    id=31, desc=cv31_name, content=cv31_subst(), version="7.0", example="a"
)
