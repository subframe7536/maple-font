from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.feature.ast.builders import EMPTY_FEAT_CONTENT
from scripts.feature.ast.nodes import Clazz, Feature, FeatureContent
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

if TYPE_CHECKING:
    from collections.abc import Sequence

_DEFAULT_INFINITE_OPTIONS = InfiniteOptions()


def get_calt(
    cls_var: Clazz,
    cls_hex_letter: Clazz,
    *,
    enabled: bool = True,
    is_italic: bool = False,
    is_normal: bool = False,
    enable_tag: bool = True,
    custom_tags: Sequence[tuple[str, str]] = (),
    remove_italic_calt: bool = False,
    infinite_options: InfiniteOptions = _DEFAULT_INFINITE_OPTIONS,
) -> Feature:
    if not enabled:
        # FontTools warns about empty feature blocks.
        return Feature("calt", EMPTY_FEAT_CONTENT, "7.0")

    lookup: list[FeatureContent] = [
        whitespace.get_lookup(cls_var, infinite_options),
        asciitilde.get_lookup(),
        cross.get_lookup(cls_hex_letter),
        markup_like.get_lookup(),
        pipe.get_equal_boundary_lookup(),
        equal_arrow.get_lookup(cls_var, infinite_options),
        escape.get_lookup(),
        hyphen_arrow.get_lookup(cls_var, infinite_options),
        pipe.get_lookup(),
    ]

    if enable_tag:
        lookup.append(tag.get_lookup(cls_var, custom_tags=custom_tags))

    if is_italic and not is_normal:
        # Removing the italic ligatures keeps the ff and tt strokes: they do not
        # depend on the `l` shape that a frozen cv35 replaces.
        lookup.append(italic.get_lookup(only_ff_tt=remove_italic_calt))

    return Feature("calt", lookup, "7.0")
