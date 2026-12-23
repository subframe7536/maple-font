from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant, Line
from scripts.feature.cv._common import GLYPHS_L


def cv35_subst():
    base_glyphs = [
        *[g for g in GLYPHS_L if g != "lslash"],
        gly("Cl"),
        gly("al"),
        gly("cl"),
        gly("el"),
        gly("il"),
        gly("ll"),
        gly("tl"),
        gly("ul"),
        gly("xl"),
        gly("all"),
        gly("ell"),
        gly("ill"),
        gly("ull"),
    ]

    # previous cv
    overwrite_glyphs = {
        gly("al"): ".cv31",
        gly("all"): ".cv31",
        gly("il"): ".cv33",
        gly("ill"): ".cv33",
    }

    suf_cv35 = ".cv35"

    result: list[Line | list[Line]] = [
        subst_map(base_glyphs, target_suffix=suf_cv35),
    ]

    for liga, suf in overwrite_glyphs.items():
        # overwrite
        result += subst_map(f"{liga}{suf}", target_suffix=suf_cv35)

    return result


cv35_name = "Alternative Italic `l` without center tail"
cv35_feat_italic = CharacterVariant(
    id=35, desc=cv35_name, content=cv35_subst(), version="7.0", example="l"
)
