from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import CharacterVariant
from scripts.feature.cv._common import GLYPHS_1, GLYPHS_L


def cv46_subst():
    ligas = [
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

    result = subst_map(
        [
            *GLYPHS_L,
            *GLYPHS_1,
            *ligas,
        ],
        target_suffix=".cv46",
    )

    # Earlier character variants may have substituted these glyphs; cv46 takes precedence over cv35.
    chained = [
        (".cv35", ".cv46", [g for g in GLYPHS_L if g != "lslash"] + ligas),
        (".cv31", ".cv31.cv46", [gly("al"), gly("all")]),
        (".cv33", ".cv33.cv46", [gly("il"), gly("ill")]),
        (".cv36", ".cv36.cv46", [gly("xl")]),
        (".cv39", ".cv39.cv46", [gly("il"), gly("ill")]),
        (".cv33.cv39", ".cv33.cv39.cv46", [gly("il"), gly("ill")]),
        (".cv31.cv35", ".cv31.cv46", [gly("al"), gly("all")]),
        (".cv33.cv35", ".cv33.cv46", [gly("il"), gly("ill")]),
        (".cv35.cv36", ".cv36.cv46", [gly("xl")]),
        (".cv33.cv35.cv39", ".cv33.cv39.cv46", [gly("il"), gly("ill")]),
    ]
    for source_suffix, target_suffix, glyphs in chained:
        result += subst_map(
            glyphs,
            source_suffix=source_suffix,
            target_suffix=target_suffix,
        )

    return result


cv46_name = "Alternative italic `l` with left bottom bar, like consolas"
cv46_feat_italic = CharacterVariant(
    id=46, desc=cv46_name, content=cv46_subst(), version="8.0", example="l1"
)
