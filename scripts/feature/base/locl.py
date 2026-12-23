from scripts.feature.ast.builders import __subst, lang, subst, subst_map
from scripts.feature.ast.builders import script as ast_script
from scripts.feature.ast.nodes import Feature, Lookup

i_acc = __subst("i", "idotaccent")
locl_0 = Lookup(
    "locl_latn_0",
    None,
    [
        ast_script("latn"),
        lang("AZE"),
        i_acc,
        lang("CRT"),
        i_acc,
        lang("KAZ"),
        i_acc,
        lang("TAT"),
        i_acc,
        lang("TRK"),
        i_acc,
    ],
)

st_acc = subst_map(
    ["S", "s", "T", "t"], source_suffix="cedilla", target_suffix="commaaccent"
)

locl_LATN = Lookup(
    "locl_latn_1",
    None,
    [
        ast_script("latn"),
        lang("ROM"),
        st_acc,
        lang("MOL"),
        st_acc,
    ],
)

glyph_2 = "periodcentered"

locl_CAT = Lookup(
    "locl_latn_2",
    None,
    [
        ast_script("latn"),
        lang("CAT"),
        subst(["l"], glyph_2, ["l"], f"{glyph_2}.loclCAT"),
        subst(["L"], glyph_2, ["L"], f"{glyph_2}.loclCAT.case"),
    ],
)

locl_NLD = Lookup(
    "locl_latn_3",
    None,
    [
        ast_script("latn"),
        lang("NLD"),
        __subst("ij acutecomb", "ij_acute"),
        __subst("IJ acutecomb", "IJ_acute"),
    ],
)

lookup_CY_BGR = Lookup(
    "CyrillicBGR",
    None,
    subst_map(
        [
            "De-cy",
            "El-cy",
            "Ef-cy",
            "ve-cy",
            "ge-cy",
            "de-cy",
            "zhe-cy",
            "ze-cy",
            "ii-cy",
            "iishort-cy",
            "igravecyr",
            "ka-cy",
            "el-cy",
            "pe-cy",
            "te-cy",
            "tse-cy",
            "sha-cy",
            "shcha-cy",
            "softsign-cy",
            "hardsign-cy",
            "iu-cy",
        ],
        target_suffix=".loclBGR",
    ),
)

lookup_CY_BGR_ITALIC = Lookup(
    "CyrillicBGR",
    None,
    subst_map(
        [
            "De-cy",
            "El-cy",
            "Ef-cy",
            "de-cy",
            "zhe-cy",
            "ze-cy",
            "ii-cy",
            "ka-cy",
            "te-cy",
            "iu-cy",
        ],
        target_suffix=".loclBGR",
    ),
)

lookup_CY_SRB = Lookup(
    "CyrillicSRB",
    None,
    subst_map(["be-cy"], target_suffix=".loclSRB"),
)

lookup_CY_SRB_ITALIC = Lookup(
    "CyrillicSRB",
    None,
    subst_map(["be-cy", "de-cy", "ge-cy", "pe-cy", "te-cy"], target_suffix=".loclSRB"),
)


# Must before all features
lookup_TW = Lookup(
    "PunctuationTW",
    "Centered punctuations",
    subst_map(
        [
            "uni3001",
            "uni3002",
            "uniFF01",
            "uniFF0C",
            "uniFF1A",
            "uniFF1B",
            "uniFF1F",
        ],
        target_suffix=".tw",
    ),
)


__locl_cn_only = [
    lang("ZHH"),
    lookup_TW.use(),
    lang("ZHT"),
    lookup_TW.use(),
]


def get_locl_feature_list(cn: bool, cn_only: bool = False, italic: bool = False):
    lookup_bgr = lookup_CY_BGR_ITALIC if italic else lookup_CY_BGR
    lookup_srb = lookup_CY_SRB_ITALIC if italic else lookup_CY_SRB
    locl = [
        locl_0,
        locl_LATN,
        locl_CAT,
        locl_NLD,
        ast_script("cyrl"),
        lang("BGR"),
        lookup_bgr.use(),
        lang("SRB"),
        lookup_srb.use(),
    ]

    if not cn:
        return [lookup_bgr, lookup_srb, Feature("locl", locl, "7.0")]

    cn_only_content = [
        item
        for script in ("DFLT", "hani", "latn")
        for item in (ast_script(script), *__locl_cn_only)
    ]
    content = cn_only_content if cn_only else locl + cn_only_content
    return [
        *([] if cn_only else [lookup_bgr, lookup_srb]),
        lookup_TW,
        Feature("locl", content, "7.0"),
        Feature("cpct", lookup_TW.use(), "8.0"),
    ]
