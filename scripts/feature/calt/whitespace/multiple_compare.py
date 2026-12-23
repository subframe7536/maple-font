from scripts.feature.ast.builders import cls_states, subst, subst_liga
from scripts.feature.ast.glyphs import SPC, cls, gly
from scripts.feature.ast.nodes import Clazz, GlyphContext
from scripts.feature.base.clazz import cls_digit, cls_space


def get_lookup(cls_var: Clazz):
    cls_leading_symbol_liga = Clazz("LeadingSymbolLiga", ["++", "--", "__"])
    cls_equal_hyphen = Clazz("EqualHyphen", ["=", "-"])
    cls_symbol_before_greater = Clazz(
        "SymbolBeforeGreater",
        ["|", "!", "~", "~", "#", "%", cls_space, cls_equal_hyphen],
    )
    cls_number = Clazz("Number", ["+", "-", cls_digit])
    cls_quote_like = Clazz("QuoteLike", ["`", "'", '"'])

    surround: list[tuple[GlyphContext, GlyphContext]] = [
        (cls_var, [cls_space, SPC, cls_leading_symbol_liga]),
        (cls_var, [SPC, cls_leading_symbol_liga]),
        (cls_var, cls(cls_var, cls_number)),
        (cls_symbol_before_greater, None),
        (None, [cls_space, cls_number]),
        (None, cls("/", cls_number, cls_equal_hyphen)),
        (cls_quote_like, cls_quote_like),
    ]

    return [
        subst_liga(
            "<<",
            ign_prefix="<",
            ign_suffix=cls("<", "~"),
        ),
        subst_liga(
            "<<<",
            ign_prefix="<",
            ign_suffix="<",
        ),
        cls_states(
            cls_leading_symbol_liga,
            cls_equal_hyphen,
            cls_symbol_before_greater,
            cls_number,
            cls_quote_like,
        ),
        subst_liga(
            ">>",
            extra_rules=[
                subst(None, ">", [">", "$"], SPC),
                subst(SPC, ">", None, gly(">>")),
            ],
            ign_prefix=cls("<", "/", ">"),
            ign_suffix=">",
            surround=surround,
        ),
        subst_liga(
            ">>>",
            ign_prefix=">",
            ign_suffix=">",
            surround=surround,
        ),
    ]
