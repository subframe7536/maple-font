import scripts.feature.ast as ast


def cv47_subst():
    glyphs = ["f", ast.gly("ff")]
    return [
        *ast.subst_map(glyphs, target_suffix=".cv47"),
        *ast.subst_map(glyphs, source_suffix=".cv32", target_suffix=".cv47"),
        *ast.subst_map(glyphs, source_suffix=".cv44", target_suffix=".cv47"),
    ]


cv47_name = "Alternative italic `f` in curly style"
cv47_feat_italic = ast.CharacterVariant(
    id=47, desc=cv47_name, content=cv47_subst(), version="8.0", example="f"
)
