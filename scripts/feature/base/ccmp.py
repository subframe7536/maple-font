from scripts.feature.ast.builders import __subst, cls_states, script, subst
from scripts.feature.ast.glyphs import cls
from scripts.feature.ast.nodes import Clazz, Feature, Line, Lookup
from scripts.feature.base.clazz import cls_uppercase

comb_top_acc = Clazz(
    "CombiningTopAccents",
    [
        "acutecomb",
        "brevecomb",
        "caroncomb",
        "circumflexcomb",
        "commaturnedabovecomb",
        "dblgravecomb",
        "dieresiscomb",
        "dotaccentcomb",
        "gravecomb",
        "hookabovecomb",
        "hungarumlautcomb",
        "macroncomb",
        "overlinecomb",
        "ringcomb",
        "tildecomb",
    ],
)

comb_non_top_acc = Clazz(
    "CombiningNonTopAccents",
    [
        "cedillacomb",
        "commaaccentcomb",
        "dotbelowcomb",
        "ogonekcomb",
        "ringbelowcomb",
        "horncomb",
        "slashlongcomb",
        "slashshortcomb",
        "strokelongcomb",
    ],
)

marks = [
    "dieresiscomb",
    "dotaccentcomb",
    "gravecomb",
    "acutecomb",
    "hungarumlautcomb",
    "circumflexcomb",
    "caroncomb",
    "brevecomb",
    "ringcomb",
    "tildecomb",
    "macroncomb",
    "hookabovecomb",
    "dblgravecomb",
    "commaturnedabovecomb",
    "horncomb",
    "dotbelowcomb",
    "commaaccentcomb",
    "cedillacomb",
    "ogonekcomb",
    "dieresis",
    "dotaccent",
    "acute",
    "hungarumlaut",
    "circumflex",
    "caron",
    "breve",
    "ring",
    "tilde",
    "macron",
    "tonos",
    "brevecomb_acutecomb",
    "brevecomb_gravecomb",
    "brevecomb_hookabovecomb",
    "brevecomb_tildecomb",
    "circumflexcomb_acutecomb",
    "circumflexcomb_gravecomb",
    "circumflexcomb_hookabovecomb",
    "circumflexcomb_tildecomb",
]

marks_comb = Clazz("Markscomb", marks)
marks_comb_case = Clazz("MarkscombCase", [f"{m}.case" for m in marks])


def comb(c1: str, c2: str) -> list[Line]:
    return [
        __subst(f"{c1}comb {c2}comb", f"{c1}comb_{c2}comb"),
        __subst(f"{c1}comb.case {c2}comb.case", f"{c1}comb_{c2}comb.case"),
    ]


def comb_jp(c1: str, c2: str) -> Line:
    return __subst(f"uni{c1} uni{c2}", f"uni{c1}{c2}")


ccmp_latn = Lookup(
    "ccmp_latn",
    None,
    [
        Line("lookupflag 0;"),
        comb("breve", "acute"),
        comb("breve", "grave"),
        comb("breve", "hookabove"),
        comb("breve", "tilde"),
        comb("circumflex", "acute"),
        comb("circumflex", "grave"),
        comb("circumflex", "hookabove"),
        comb("circumflex", "tilde"),
    ],
)
start_other = cls("i", "i-cy", "iogonek", "idotbelow", "j", "je-cy")
end_other = cls(
    "idotless",
    "idotless",
    "iogonekdotless",
    "idotbelowdotless",
    "jdotless",
    "jdotless",
)

ccmp_other_name = "ccmp_other"
ccmp_other = Lookup(
    ccmp_other_name,
    None,
    [
        subst(
            None,
            start_other,
            comb_top_acc,
            end_other,
        ),
        subst(
            None,
            start_other,
            [comb_non_top_acc, comb_top_acc],
            end_other,
        ),
        subst(marks_comb, marks_comb, None, marks_comb_case),
        subst(cls_uppercase, marks_comb, None, marks_comb_case),
        subst(None, marks_comb, marks_comb_case, marks_comb_case),
        subst(marks_comb_case, marks_comb, None, marks_comb_case),
    ],
)

ccmp_jp = Lookup(
    "ccmp_jp",
    None,
    [
        comb_jp("3042", "3099"),
        comb_jp("3044", "3099"),
        comb_jp("3048", "3099"),
        comb_jp("304A", "3099"),
        comb_jp("304B", "309A"),
        comb_jp("304D", "309A"),
        comb_jp("304F", "309A"),
        comb_jp("3051", "309A"),
        comb_jp("3053", "309A"),
        comb_jp("3093", "3099"),
        comb_jp("30A2", "3099"),
        comb_jp("30A4", "3099"),
        comb_jp("30A8", "3099"),
        comb_jp("30AA", "3099"),
        comb_jp("30AB", "309A"),
        comb_jp("30AD", "309A"),
        comb_jp("30AF", "309A"),
        comb_jp("30B1", "309A"),
        comb_jp("30B3", "309A"),
        comb_jp("30BB", "309A"),
        comb_jp("30C4", "309A"),
        comb_jp("30C8", "309A"),
        comb_jp("30F3", "3099"),
    ],
)


def get_ccmp_feature(cn: bool, cn_only: bool = False):
    if cn and cn_only:
        return Feature("ccmp", ccmp_jp, "7.0")

    return Feature(
        "ccmp",
        [
            cls_states(comb_top_acc, comb_non_top_acc, marks_comb, marks_comb_case),
            ccmp_other,
            ccmp_latn,
            # Register kana composition with the default language systems before
            # any script statement restricts the following lookups.
            ccmp_jp if cn else None,
            script("latn"),
            ccmp_other.use(),
            script("cyrl"),
            ccmp_other.use(),
        ],
        "7.0",
    )
