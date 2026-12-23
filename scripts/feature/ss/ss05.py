from scripts.feature.ast.builders import subst_map
from scripts.feature.ast.nodes import StylisticSet


def ss05_subst():
    return [subst_map("\\", source_suffix=".liga")]


ss05_name = 'Revert thin backslash in escape symbols (`\\\\`, `\\"`, `\\.` ...)'
ss05_feat = StylisticSet(
    id=5, desc=ss05_name, content=ss05_subst(), version="7.0", example="\\\\"
)
