from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.glyphs import cls


def get_lookup(*, only_ff_tt: bool = False):
    """Italic connected-stroke ligatures.

    ``only_ff_tt`` keeps the ``ff`` and ``tt`` rules only. A frozen cv35 or cv46
    replaces the connected ``l`` ligatures with plain letters, but runtime
    cv35 leaves the ``ff`` and ``tt`` strokes untouched.
    """
    rules = [
        subst_liga("Cl", desc="italic Cl", ign_suffix="l"),
        subst_liga("al", desc="italic al", ign_suffix="l"),
        subst_liga("cl", desc="italic cl", ign_suffix="l"),
        subst_liga("el", desc="italic el", ign_suffix="l"),
        subst_liga("il", desc="italic il", ign_suffix="l"),
        subst_liga("tl", desc="italic tl", ign_suffix="l"),
        subst_liga("ul", desc="italic ul", ign_suffix="l"),
        subst_liga("xl", desc="italic xl", ign_suffix="l"),
        subst_liga("ff", desc="italic ff", ign_prefix="f", ign_suffix="f"),
        subst_liga("tt", desc="italic tt", ign_prefix="t", ign_suffix=cls("t", "l")),
        subst_liga("all", desc="italic all", ign_suffix="l"),
        subst_liga("ell", desc="italic ell", ign_suffix="l"),
        subst_liga("ill", desc="italic ill", ign_suffix="l"),
        subst_liga("ull", desc="italic ull", ign_suffix="l"),
        subst_liga(
            "ll",
            desc="italic ll",
            ign_prefix=cls(
                "C",
                "a",
                "c",
                "e",
                "i",
                "t",
                "u",
                "x",
            ),
            ign_suffix="l",
        ),
    ]
    if only_ff_tt:
        return rules[8:10]
    return rules
