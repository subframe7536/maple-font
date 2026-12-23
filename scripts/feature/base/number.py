from scripts.feature.ast.builders import __subst, subst, subst_map
from scripts.feature.ast.glyphs import cls
from scripts.feature.ast.nodes import Feature, Lookup

_number_list = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
]
clazz_number = cls(_number_list)
clazz_numr = cls([f"{n}.numr" for n in _number_list])
clazz_dnom = cls([f"{n}.dnom" for n in _number_list])

zero = subst_map(
    ["zero", "zero.dnom", "zero.numr", "zeroinferior", "zerosuperior"],
    target_suffix=".zero",
)

sinf = subst_map(_number_list, target_suffix="inferior")
# subs is same as sinf, use another instance to correct indent
subs = subst_map(_number_list, target_suffix="inferior")
sups = subst_map(_number_list, target_suffix="superior")
numr = subst_map(_number_list, target_suffix=".numr")
dnom = subst_map(_number_list, target_suffix=".dnom")
ordn = [
    subst(clazz_number, cls("A", "a"), None, "ordfeminine"),
    subst(clazz_number, cls("O", "o"), None, "ordmasculine"),
    __subst("N o period", "numero"),
]

frac = [
    Lookup("FRAC", None, [subst(None, "/", None, "fraction")]),
    Lookup(
        "UP",
        None,
        [subst(None, clazz_number, None, clazz_numr)],
    ),
    Lookup(
        "DOWN",
        None,
        [
            subst("fraction", clazz_numr, None, clazz_dnom),
            subst(
                clazz_dnom,
                clazz_numr,
                None,
                clazz_dnom,
            ),
        ],
    ),
]


def get_number_feature_list():
    return [
        Feature("sinf", sinf, "7.0"),
        Feature("subs", subs, "7.0"),
        Feature("sups", sups, "7.0"),
        Feature("numr", numr, "7.0"),
        Feature("dnom", dnom, "7.0"),
        Feature("frac", frac, "7.0"),
        Feature("ordn", ordn, "7.0"),
        Feature("zero", zero, "7.0"),
    ]
