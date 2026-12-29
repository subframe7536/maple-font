from scripts.feature.ast.builders import langsys
from scripts.feature.ast.nodes import Line


def get_lang_list(cn: bool = False):
    return [
        Line(""),
        langsys("DFLT", "dflt"),
        *([langsys("DFLT", lang) for lang in ("ZHH", "ZHT")] if cn else []),
        Line(""),
        langsys("latn", "dflt"),
        langsys("latn", "AZE"),
        langsys("latn", "CRT"),
        langsys("latn", "KAZ"),
        langsys("latn", "TAT"),
        langsys("latn", "TRK"),
        langsys("latn", "ROM"),
        langsys("latn", "MOL"),
        langsys("latn", "CAT"),
        langsys("latn", "NLD"),
        langsys("cyrl", "dflt"),
        langsys("cyrl", "BGR"),
        langsys("cyrl", "SRB"),
        *(
            [
                langsys(script, lang)
                for script in ("hani", "latn")
                for lang in ("ZHH", "ZHT")
            ]
            + [langsys(script, "dflt") for script in ("hani", "kana", "hang")]
            if cn
            else []
        ),
    ]


def get_lang_list_cn_only():
    return [
        Line(""),
        langsys("DFLT", "dflt"),
        langsys("DFLT", "ZHH"),
        langsys("DFLT", "ZHT"),
        Line(""),
        langsys("latn", "dflt"),
        langsys("latn", "ZHH"),
        langsys("latn", "ZHT"),
        langsys("hani", "dflt"),
        langsys("hani", "ZHH"),
        langsys("hani", "ZHT"),
        langsys("kana", "dflt"),
        langsys("hang", "dflt"),
    ]
