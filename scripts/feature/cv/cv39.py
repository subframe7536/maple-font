from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_I


# https://github.com/subframe7536/maple-font/issues/324
def cv39_subst():
    def gen(*suffix_list: str):
        result: list[str] = []

        for suf in suffix_list:
            result.append(gly("il", suf))
            result.append(gly("ill", suf))

        return result

    return [
        subst_map(
            GLYPHS_I,
            target_suffix=".cv39",
        ),
        subst_map(
            GLYPHS_I,
            source_suffix=".cv33",
            target_suffix=".cv39",
        ),
        subst_map(
            gen("", ".cv33", ".cv33.cv35"),
            target_suffix=".cv39",
        ),
        subst_map(
            gen(""),
            source_suffix=".cv46",
            target_suffix=".cv39.cv46",
        ),
        subst_map(
            gen(""),
            source_suffix=".cv33.cv46",
            target_suffix=".cv33.cv39.cv46",
        ),
    ]


cv39_name = "Alternative Italic `i` without bottom bar"
cv39_feat_italic = CharacterVariant(
    id=39, desc=cv39_name, content=cv39_subst(), version="7.1", example="i"
)
