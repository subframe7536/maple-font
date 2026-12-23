from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant


def cv36_subst():
    return [
        subst_map(
            [
                "x",
                "ha-cy",
                "hadescender-cy",
                "hahook-cy",
                "hastroke-cy",
                gly("xl"),
                gly("xl", ".cv35"),
            ],
            target_suffix=".cv36",
        ),
        subst_map(
            gly("xl"),
            source_suffix=".cv46",
            target_suffix=".cv36.cv46",
        ),
    ]


cv36_name = "Alternative Italic `x` without top and bottom tails"
cv36_feat_italic = CharacterVariant(
    id=36, desc=cv36_name, content=cv36_subst(), version="7.0", example="x"
)
