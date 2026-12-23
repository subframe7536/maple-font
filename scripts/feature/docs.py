"""Render descriptions for the OpenType feature documentation."""

import re
from html import escape
from itertools import zip_longest

from scripts.feature import italic, regular
from scripts.feature.ast.nodes import Lookup
from scripts.feature.calt import get_calt
from scripts.feature.catalog import CJK_FEATURES, ZERO_DESC

_ITALIC_CODE = re.compile(r"`([^`]+)`")


def _calt_cell(desc: str) -> str:
    if not desc:
        return "<td></td>"
    text = escape(desc)
    if text.startswith("italic "):
        text = f"<em>{text.removeprefix('italic ')}</em>"
    return f"<td><code>{text}</code></td>"


def get_all_calt_text() -> str:
    calt = get_calt(regular.cls_var, regular.cls_hex_letter, is_italic=True)
    descriptions = []
    for item in calt.content:
        if not isinstance(item, Lookup) or not item.desc:
            continue
        if item.name == "escape":
            descriptions.append(item.desc.replace("\\ ", "\\\\ "))
        elif item.name.startswith("infinite"):
            descriptions.extend(item.desc.split(" "))
        elif not item.name.endswith("__"):
            descriptions.append(item.desc)

    # Static and infinite lookups can describe the same sequence.
    entries = list(dict.fromkeys(descriptions))
    size = (len(entries) + 2) // 3
    columns = entries[:size], entries[size : 2 * size], entries[2 * size :]
    rows = [
        "<tr>" + "".join(map(_calt_cell, row)) + "</tr>"
        for row in zip_longest(*columns, fillvalue="")
    ]
    return "\n".join(["<table>", *rows, "</table>"])


def get_cv_desc() -> str:
    return "\n".join(
        [cv.desc_item() for cv in regular.cv_list()] + [f"- [v7.0] zero: {ZERO_DESC}"]
    )


def get_cv_italic_desc() -> str:
    return "\n".join(
        _ITALIC_CODE.sub(r"_`\1`_", cv.desc_item())
        for cv in italic.cv_list()
        if 30 < cv.id < 61
    )


def get_cv_cn_desc() -> str:
    return "\n".join(cv.desc_item() for cv in CJK_FEATURES)


def get_ss_desc() -> str:
    result = {}
    for ss in regular.ss_list() + italic.ss_list():
        if ss.id in result:
            continue
        desc = ss.desc_item()
        if ss.id == 5:
            desc = desc.replace("`\\\\`", "`\\\\\\\\`")
        elif ss.id == 6:
            desc = _ITALIC_CODE.sub(r"_`\1`_", desc)
        result[ss.id] = desc
    return "\n".join(sorted(result.values()))
