from scripts.feature.ast.builders import subst_liga
from scripts.feature.ast.nodes import StylisticSet
from scripts.feature.calt.tag import built_in_tag_text


def ss03_subst():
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
        arr = ["["] + [f"@{g.upper()}" for g in text] + ["]"]
        result.append(
            subst_liga(
                arr,
                target=f"tag_{text}.liga",
                lookup_name=f"tag_{text}.liga.ss03",
                desc=f"[{text}]",
            )
        )
    return result


ss03_name = "Allow to use any case in all tags"
ss03_feat = StylisticSet(
    id=3, desc=ss03_name, content=ss03_subst(), version="7.0", example="[info]"
)
