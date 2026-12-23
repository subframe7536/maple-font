from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import StylisticSet


def ss01_subst():
    return subst_map(
        [
            "==",
            "===",
            "!=",
            "!==",
            "=/=",
        ],
        target_suffix=".ss01",
    )


ss01_name = "Broken multiple equals ligatures (`==`, `===`, `!=`, `!==` ...)"
ss01_feat = StylisticSet(
    id=1, desc=ss01_name, content=ss01_subst(), version="7.0", example="=="
)
