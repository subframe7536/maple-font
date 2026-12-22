from __future__ import annotations

from scripts.feature import ast
from scripts.feature.calt import (
    asciitilde,
    cross,
    equal_arrow,
    escape,
    hyphen_arrow,
    italic,
    markup_like,
    pipe,
    tag,
    whitespace,
)
from scripts.feature.calt._infinite_utils import InfiniteOptions

_DEFAULT_INFINITE_OPTIONS = InfiniteOptions()


def get_calt(
    cls_var: ast.Clazz,
    cls_hex_letter: ast.Clazz,
    *,
    enabled: bool = True,
    is_italic: bool = False,
    is_normal: bool = False,
    enable_tag: bool = True,
    remove_italic_calt: bool = False,
    infinite_options: InfiniteOptions = _DEFAULT_INFINITE_OPTIONS,
) -> ast.Feature:
    if not enabled:
        # FontTools warns about empty feature blocks.
        return ast.Feature("calt", ast.EMPTY_FEAT_CONTENT, "7.0")

    lookup: list[ast.FeatureContent] = [
        whitespace.get_lookup(cls_var, infinite_options),
        asciitilde.get_lookup(),
        cross.get_lookup(cls_hex_letter),
        markup_like.get_lookup(),
        equal_arrow.get_lookup(cls_var, infinite_options),
        escape.get_lookup(),
        hyphen_arrow.get_lookup(cls_var, infinite_options),
        pipe.get_lookup(),
    ]

    if enable_tag:
        lookup.append(tag.get_lookup(cls_var))

    if is_italic and not is_normal and not remove_italic_calt:
        lookup.append(italic.get_lookup())

    return ast.Feature("calt", lookup, "7.0")
