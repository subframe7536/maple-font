from scripts.feature.ast.builders import clone_empty, filter_empty
from scripts.feature.ast.glyphs import gly
from scripts.feature.ast.nodes import Clazz
from scripts.feature.base.clazz import cls_digit, get_base_class_list
from scripts.feature.calt._infinite_utils import InfiniteOptions
from scripts.feature.cv import (
    cv01,
    cv02,
    cv03,
    cv04,
    cv05,
    cv06,
    cv07,
    cv08,
    cv09,
    cv10,
    cv11,
    cv12,
    cv13,
    cv14,
    cv15,
    cv31,
    cv32,
    cv33,
    cv34,
    cv35,
    cv36,
    cv37,
    cv38,
    cv39,
    cv40,
    cv41,
    cv42,
    cv43,
    cv44,
    cv45,
    cv46,
    cv47,
    cv61,
    cv62,
    cv63,
    cv64,
    cv65,
    cv66,
    cv67,
    cv68,
    cv69,
)
from scripts.feature.ss import (
    ss01,
    ss02,
    ss03,
    ss04,
    ss05,
    ss06,
    ss07,
    ss08,
    ss09,
    ss10,
    ss11,
    ss12,
    ss13,
)

cls_a = Clazz("A", ["A", "a", "a.cv31"])
cls_b = Clazz("B", ["B", "b"])
cls_c = Clazz("C", ["C", "c"])
cls_d = Clazz("D", ["D", "d"])
cls_e = Clazz("E", ["E", "e"])
cls_f = Clazz("F", ["F", "f", "f.cv32", "f.cv44", "f.cv47"])
cls_g = Clazz("G", ["G", "g", "g.cv38"])
cls_h = Clazz("H", ["H", "h"])
cls_i = Clazz("I", ["I", "i", "i.cv33", "i.cv39"])
cls_j = Clazz("J", ["J", "j", "j.cv33", "J.cv40"])
cls_k = Clazz("K", ["K", "k", "k.cv34"])
cls_l = Clazz("L", ["L", "l", "l.cv35", "l.cv46"])
cls_m = Clazz("M", ["M", "m"])
cls_n = Clazz("N", ["N", "n"])
cls_o = Clazz("O", ["O", "o"])
cls_p = Clazz("P", ["P", "p"])
cls_q = Clazz("Q", ["Q", "q", "Q.cv01"])
cls_r = Clazz("R", ["R", "r", "r.cv41"])
cls_s = Clazz("S", ["S", "s"])
cls_t = Clazz("T", ["T", "t"])
cls_u = Clazz("U", ["U", "u", "u.cv45"])
cls_v = Clazz("V", ["V", "v"])
cls_w = Clazz("W", ["W", "w"])
cls_x = Clazz("X", ["X", "x", "x.cv36"])
cls_y = Clazz("Y", ["Y", "y", "y.cv37"])
cls_z = Clazz("Z", ["Z", "z", "Z.cv43", "z.cv43"])
a_l = Clazz(
    "AL",
    [
        gly("al"),
        gly("al", ".cv31"),
        gly("al", ".cv35"),
        gly("al", ".cv31.cv35"),
        gly("al", ".cv46"),
        gly("al", ".cv31.cv46"),
        gly("al", ".ss06"),
    ],
)

cls_letters_list = [
    cls_a,
    cls_b,
    cls_c,
    cls_d,
    cls_e,
    cls_f,
    cls_g,
    cls_h,
    cls_i,
    cls_j,
    cls_k,
    cls_l,
    cls_m,
    cls_n,
    cls_o,
    cls_p,
    cls_q,
    cls_r,
    cls_s,
    cls_t,
    cls_u,
    cls_v,
    cls_w,
    cls_x,
    cls_y,
    cls_z,
]

cls_var = Clazz("Var", ["_", "__", *cls_letters_list, cls_digit])
cls_hex_letter = Clazz("HexLetter", [cls_a, cls_b, cls_c, cls_d, cls_e, cls_f])

class_list = [
    *get_base_class_list(True),
    *cls_letters_list,
    a_l,
    cls_var,
    cls_hex_letter,
]


regular_prefix = "[Regular Only]"
_DEFAULT_INFINITE_OPTIONS = InfiniteOptions()


def cv_list(
    full: bool = False, infinite_options: InfiniteOptions = _DEFAULT_INFINITE_OPTIONS
):
    return filter_empty(
        [
            cv01.cv01_feat(infinite_options),
            clone_empty(cv02.cv02_feat_regular, regular_prefix),
            clone_empty(cv03.cv03_feat_regular, regular_prefix),
            clone_empty(cv04.cv04_feat_regular, regular_prefix),
            clone_empty(cv05.cv05_feat_regular, regular_prefix),
            clone_empty(cv06.cv06_feat_regular, regular_prefix),
            clone_empty(cv07.cv07_feat_regular, regular_prefix),
            clone_empty(cv08.cv08_feat_regular, regular_prefix),
            clone_empty(cv09.cv09_feat_regular, regular_prefix),
            clone_empty(cv10.cv10_feat_regular, regular_prefix),
            clone_empty(cv11.cv11_feat_regular, regular_prefix),
            clone_empty(cv12.cv12_feat_regular, regular_prefix),
            clone_empty(cv13.cv13_feat_regular, regular_prefix),
            clone_empty(cv14.cv14_feat_regular, regular_prefix),
            clone_empty(cv15.cv15_feat_regular, regular_prefix),
            cv31.cv31_feat_italic,
            cv32.cv32_feat_italic,
            cv33.cv33_feat_italic,
            cv34.cv34_feat_italic,
            cv35.cv35_feat_italic,
            cv36.cv36_feat_italic,
            cv37.cv37_feat_italic,
            cv38.cv38_feat_italic,
            cv39.cv39_feat_italic,
            cv40.cv40_feat_italic,
            cv41.cv41_feat_italic,
            cv42.cv42_feat_italic,
            cv43.cv43_feat_italic,
            cv44.cv44_feat_italic,
            cv45.cv45_feat_italic,
            cv46.cv46_feat_italic,
            cv47.cv47_feat_italic,
            cv61.cv61_feat,
            cv62.cv62_feat,
            cv63.cv63_feat,
            cv64.cv64_feat,
            cv65.cv65_feat,
            cv66.cv66_feat,
            cv67.cv67_feat,
            cv68.cv68_feat,
            cv69.cv69_feat,
        ],
        full,
    )


def ss_list(full: bool = False):
    return filter_empty(
        [
            ss01.ss01_feat,
            ss02.ss02_feat,
            ss03.ss03_feat(italic=True),
            ss04.ss04_feat,
            ss05.ss05_feat,
            ss06.ss06_feat,
            ss07.ss07_feat,
            ss08.ss08_feat,
            ss09.ss09_feat,
            ss10.ss10_feat,
            ss11.ss11_feat,
            ss12.ss12_feat(italic=True),
            ss13.ss13_feat(italic=True),
        ],
        full,
    )
