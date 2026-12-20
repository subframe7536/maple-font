import scripts.feature.ast as ast


def get_lang_list(cn: bool = False):
    return [
        ast.Line(""),
        ast.langsys("DFLT", "dflt"),
        *([ast.langsys("DFLT", lang) for lang in ("ZHH", "ZHT")] if cn else []),
        ast.Line(""),
        ast.langsys("latn", "dflt"),
        ast.langsys("latn", "AZE"),
        ast.langsys("latn", "CRT"),
        ast.langsys("latn", "KAZ"),
        ast.langsys("latn", "TAT"),
        ast.langsys("latn", "TRK"),
        ast.langsys("latn", "ROM"),
        ast.langsys("latn", "MOL"),
        ast.langsys("latn", "CAT"),
        *(
            [
                ast.langsys(script, lang)
                for script in ("hani", "latn")
                for lang in ("ZHH", "ZHT")
            ]
            + [ast.langsys(script, "dflt") for script in ("hani", "kana", "hang")]
            if cn
            else []
        ),
    ]
