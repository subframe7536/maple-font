from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import StylisticSet


def ss06_subst():
    # Only handle glyphs that contains:
    # - default letter & default `l`
    # - default `ll`
    # - `ff`
    # - `tt`
    return subst_map(
        [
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
            gly("all", ".cv31"),
            gly("ell"),
            gly("ill"),
            gly("ill", ".cv33"),
            gly("ill", ".cv39"),
            gly("ill", ".cv33.cv39"),
            gly("ull"),
            gly("ff"),
            gly("ff", ".cv32"),
            gly("ff", ".cv44"),
            gly("ff", ".cv47"),
            gly("tt"),
        ],
        target_suffix=".ss06",
    )


ss06_name = "Break connected strokes between italic letters (`al`, `il`, `ull` ...)"
ss06_feat = StylisticSet(
    id=6, desc=ss06_name, content=ss06_subst(), version="7.0", example="all"
)
