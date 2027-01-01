"""Assemble OpenType feature source for one font variant."""

from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.feature import italic, regular
from scripts.feature.ast.builders import create
from scripts.feature.base import get_base_feature_cn_only, get_base_features
from scripts.feature.base.lang import get_lang_list, get_lang_list_cn_only
from scripts.feature.calt import get_calt
from scripts.feature.calt._infinite_utils import InfiniteOptions
from scripts.feature.catalog import CJK_FEATURES

if TYPE_CHECKING:
    from collections.abc import Sequence


def generate_fea_string(
    *,
    is_italic: bool = False,
    is_cn: bool = False,
    is_normal: bool = False,
    is_calt: bool = True,
    enable_infinite: bool = True,
    enable_tag: bool = True,
    custom_tags: Sequence[tuple[str, str]] = (),
    remove_italic_calt: bool = False,
) -> str:
    style = italic if is_italic else regular
    infinite = InfiniteOptions(enable_infinite)
    calt = get_calt(
        style.cls_var,
        style.cls_hex_letter,
        enabled=is_calt,
        is_italic=is_italic,
        is_normal=is_normal,
        enable_tag=enable_tag,
        custom_tags=custom_tags,
        remove_italic_calt=remove_italic_calt,
        infinite_options=infinite,
    )
    return create(
        [
            style.class_list,
            get_lang_list(is_cn),
            get_base_features(calt, is_cn=is_cn, is_italic=is_italic),
            style.cv_list(full=True, infinite_options=infinite),
            CJK_FEATURES if is_cn else (),
            style.ss_list(full=True),
        ]
    )


def generate_fea_string_cn_only() -> str:
    return create([get_lang_list_cn_only(), get_base_feature_cn_only(), CJK_FEATURES])
