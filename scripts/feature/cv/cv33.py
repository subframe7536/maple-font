from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_I


def cv33_subst():
    def gen(*suffix_list: str):
        result: list[str] = []

        for suf in suffix_list:
            result.append(gly("il", suf))
            result.append(gly("ill", suf))

        return result

    return [
        subst_map(
            [
                *GLYPHS_I,
                "j",
                "jcircumflex",
                "jdotless",
                "je-cy",
                *gen(""),
            ],
            target_suffix=".cv33",
        ),
        subst_map(
            gen(""),
            source_suffix=".cv46",
            target_suffix=".cv33.cv46",
        ),
    ]


cv33_name = "Alternative Italic `i` and `j` with left bottom bar and horizen top bar"
cv33_feat_italic = CharacterVariant(
    id=33, desc=cv33_name, content=cv33_subst(), version="7.0", example="i"
)
