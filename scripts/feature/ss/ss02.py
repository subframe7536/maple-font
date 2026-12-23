from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import StylisticSet


def ss02_subst():
    return subst_map(
        [
            "<=",
            ">=",
        ],
        target_suffix=".ss02",
    )


ss02_name = "Broken compare and equal ligatures (`<=`, `>=`)"
ss02_feat = StylisticSet(
    id=2, desc=ss02_name, content=ss02_subst(), version="7.0", example=">="
)
