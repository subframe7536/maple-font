from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.glyphs import cls, gly
from scripts.feature.ast.nodes import StylisticSet


def ss07_subst():
    return [
        subst_liga(
            ">>",
            lookup_name=f"relax_{gly('>>')}",
            ign_prefix=cls(">", "/", "<"),
            ign_suffix=">",
        ),
        subst_liga(
            ">>>",
            lookup_name=f"relax_{gly('>>>')}",
            ign_prefix=">",
            ign_suffix=">",
        ),
    ]


ss07_name = "Relax the conditions for multiple greaters ligatures (`>>` or `>>>`)"
ss07_feat = StylisticSet(
    id=7, desc=ss07_name, content=ss07_subst(), version="7.0", example=">>>"
)
