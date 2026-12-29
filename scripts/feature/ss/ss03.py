from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.nodes import StylisticSet
from scripts.feature.calt.tag import built_in_tag_text


def _tag_glyphs(text: str, use_al_liga: bool = False) -> list[str]:
    if not use_al_liga:
        return ["["] + [f"@{g.upper()}" for g in text] + ["]"]
    glyphs: list[str] = ["["]
    i = 0
    while i < len(text):
        if text[i : i + 2] == "al":
            glyphs.extend(["SPC", "@AL"])
            i += 2
        else:
            glyphs.append(f"@{text[i].upper()}")
            i += 1
    glyphs.append("]")
    return glyphs


def ss03_subst(italic: bool = False):
    # There are many classes for letters, allows to use letters in any case
    # e.g. `@I @N @F @O` matches:
    #   - INFO
    #   - INFo
    #   - INfO
    #   - INfo
    #   - InFO
    #   - InFo
    #   - InfO
    #   - Info
    #   - iNFO
    #   - iNFo
    #   - iNfO
    #   - iNfo
    #   - inFO
    #   - inFo
    #   - infO
    #   - info
    result = []
    for text in built_in_tag_text:
        arr = _tag_glyphs(text)
        result.append(
            subst_liga(
                arr,
                target=f"tag_{text}.liga",
                lookup_name=f"tag_{text}.liga.ss03",
                desc=f"[{text}]",
            )
        )
        # In italic fonts, calt's `a_l.liga` replaces lowercase `al` with `SPC @AL`
        # before ss03 runs (e.g. [fatal], [alert], [critical]).
        if italic and "al" in text:
            result.append(
                subst_liga(
                    _tag_glyphs(text, use_al_liga=True),
                    target=f"tag_{text}.liga",
                    lookup_name=f"tag_{text}.liga.ss03.al",
                    desc=f"[{text}] (italic al ligature)",
                )
            )
    return result


ss03_name = "Allow to use any case in all tags"


def ss03_feat(italic: bool = False):
    return StylisticSet(
        id=3,
        desc=ss03_name,
        content=ss03_subst(italic=italic),
        version="7.0",
        example="[info]",
    )
