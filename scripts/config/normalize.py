from __future__ import annotations

import argparse
import math
from typing import TYPE_CHECKING, Any, Literal

from scripts.feature.calt.tag import custom_tag_lookup_name, validate_custom_tag
from scripts.font_ops.names import INSTANCE_WEIGHT_MAPPING

if TYPE_CHECKING:
    from collections.abc import Iterable

BuiltinCJKLocaleId = Literal["cn", "jp", "tc", "kr"]
BUILTIN_CJK_LOCALES: tuple[BuiltinCJKLocaleId, ...] = ("cn", "jp", "tc", "kr")
BuildFormatId = Literal["variable", "ttf", "ttf-autohint", "otf", "woff2"]
BUILD_FORMATS: tuple[BuildFormatId, ...] = (
    "variable",
    "ttf",
    "ttf-autohint",
    "otf",
    "woff2",
)
DEFAULT_BUILD_FORMATS: tuple[BuildFormatId, ...] = ("variable", "ttf", "otf")
# Formats that ``--debug`` builds skip to stay fast.
DEBUG_SKIPPED_FORMATS: tuple[BuildFormatId, ...] = ("otf", "woff2")
CJKOutputFormat = Literal["static", "variable"]

WIDTH_MAP = {
    "default": 600,
    "narrow": 550,
    "slim": 500,
}


def _parse_codepoint(value: Any, field: str) -> int:
    if not isinstance(value, str) or not value.startswith("0x"):
        raise ValueError(f"{field} must use 0x-prefixed hexadecimal notation")
    digits = value[2:]
    if not 4 <= len(digits) <= 6 or any(
        character not in "0123456789abcdefABCDEF" for character in digits
    ):
        raise ValueError(f"Invalid Unicode codepoint for {field}: {value}")
    codepoint = int(digits, 16)
    if codepoint > 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
        raise ValueError(f"Invalid Unicode scalar for {field}: {value}")
    return codepoint


def parse_codepoint_alias(value: Any) -> dict[int, int]:
    if not isinstance(value, dict):
        raise ValueError("codepoint_alias must be an object")
    mapping: dict[int, int] = {}
    for raw_alias, raw_source in value.items():
        alias = _parse_codepoint(raw_alias, "codepoint_alias key")
        source = _parse_codepoint(raw_source, f"codepoint_alias[{raw_alias}]")
        if alias == source:
            raise ValueError(f"Codepoint alias cannot map to itself: {raw_alias}")
        mapping[alias] = source
    return mapping


def parse_custom_tag(value: Any) -> list[tuple[str, str]]:
    if not isinstance(value, list):
        raise ValueError("custom_tag must be an array of {source, target} objects")
    parsed: list[tuple[str, str]] = []
    seen_lookups: dict[str, str] = {}
    for index, entry in enumerate(value):
        field = f"custom_tag[{index}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{field} must be an object with 'source' and 'target'")
        source = entry.get("source")
        target = entry.get("target")
        if not isinstance(source, str) or not source:
            raise ValueError(f"{field}.source must be a non-empty string")
        if not isinstance(target, str) or not target:
            raise ValueError(f"{field}.target must be a non-empty string")
        try:
            validate_custom_tag(source, target)
        except ValueError as error:
            raise ValueError(f"{field}: {error}") from error
        lookup_name = custom_tag_lookup_name(source)
        if lookup_name in seen_lookups:
            previous = seen_lookups[lookup_name]
            raise ValueError(
                f"{field}.source '{source}' conflicts with '{previous}' "
                f"(duplicate lookup name '{lookup_name}')"
            )
        seen_lookups[lookup_name] = source
        parsed.append((source, target))
    return parsed


def serialize_codepoint_alias(mapping: dict[int, int]) -> dict[str, str]:
    return {
        f"0x{alias:04X}": f"0x{source:04X}" for alias, source in sorted(mapping.items())
    }


def default_feature_freeze() -> dict[str, str]:
    return {
        "cv01": "ignore",
        "cv02": "ignore",
        "cv03": "ignore",
        "cv04": "ignore",
        "cv05": "ignore",
        "cv06": "ignore",
        "cv07": "ignore",
        "cv08": "ignore",
        "cv09": "ignore",
        "cv10": "ignore",
        "cv11": "ignore",
        "cv12": "ignore",
        "cv13": "ignore",
        "cv14": "ignore",
        "cv15": "ignore",
        "cv31": "ignore",
        "cv32": "ignore",
        "cv33": "ignore",
        "cv34": "ignore",
        "cv35": "ignore",
        "cv36": "ignore",
        "cv37": "ignore",
        "cv38": "ignore",
        "cv39": "ignore",
        "cv40": "ignore",
        "cv41": "ignore",
        "cv42": "ignore",
        "cv43": "ignore",
        "cv44": "ignore",
        "cv45": "ignore",
        "cv46": "ignore",
        "cv47": "ignore",
        "cv61": "ignore",
        "cv62": "ignore",
        "cv63": "ignore",
        "cv64": "ignore",
        "cv65": "ignore",
        "cv66": "ignore",
        "cv67": "ignore",
        "cv68": "ignore",
        "cv69": "ignore",
        "cv95": "ignore",
        "cv96": "ignore",
        "cv97": "ignore",
        "cv98": "ignore",
        "cv99": "ignore",
        "ss01": "ignore",
        "ss02": "ignore",
        "ss03": "ignore",
        "ss04": "ignore",
        "ss05": "ignore",
        "ss06": "ignore",
        "ss07": "ignore",
        "ss08": "ignore",
        "ss09": "ignore",
        "ss10": "ignore",
        "ss11": "ignore",
        "ss12": "ignore",
        "ss13": "ignore",
        "zero": "ignore",
    }


def validate_feature_names(names: Iterable[str], source: str) -> None:
    """Reject names that are not freezable features, suggesting the right case.

    ``source`` names the option or config key for the error message. Feature
    tags are lowercase (``ss01``, ``cv35``, ``zero``); ``calt`` is not a
    freezable feature, ligatures are controlled with ``--liga`` / ``--no-liga``.
    """
    known = default_feature_freeze()
    by_lower = {name.lower(): name for name in known}
    for name in names:
        if name in known:
            continue
        suggestion = by_lower.get(name.lower())
        if suggestion is not None:
            hint = f"; did you mean {suggestion!r}? Feature names are lowercase"
        elif name.lower() == "calt":
            hint = (
                "; ligatures are controlled with --liga / --no-liga, not as a feature"
            )
        else:
            hint = "; see documentation/opentype-features.md for the available features"
        raise ValueError(f"Unknown feature {name!r} in {source}{hint}")


def normalize_feature_freeze(config: dict[str, str], calt: bool) -> dict[str, str]:
    normalized: dict[str, str] = {}
    invalid_items: list[tuple[str, str]] = []
    for key, value in config.items():
        value_upper = value.upper()
        if value_upper.startswith("ENABLE"):
            normalized[key] = "1"
        elif value_upper.startswith("DISABLE"):
            normalized[key] = "-1"
        elif value_upper.startswith("IGNORE"):
            normalized[key] = "0"
        else:
            invalid_items.append((key, value))

    if invalid_items:
        report = ", ".join(f"{key}: {value}" for key, value in invalid_items)
        raise TypeError(f"Invalid freeze config item: {{ {report} }}")

    normalized["calt"] = "1" if calt else "0"
    return normalized


def format_freeze_config(config: dict[str, str]) -> str:
    """Format resolved feature freeze states for font metadata."""
    return "".join(
        f"+{tag};"
        if status == "1"
        else f"-{tag};"
        if status == "-1" or (tag == "calt" and status == "0")
        else ""
        for tag, status in sorted(config.items())
    )


def default_weight_mapping() -> dict[str, int]:
    return dict(INSTANCE_WEIGHT_MAPPING)


def parse_line_height(value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError("line_height must be a positive finite number")
    return float(value)


def parse_scale_factor(value: Any) -> tuple[float, float]:
    if isinstance(value, tuple) and len(value) == 2:
        return float(value[0]), float(value[1])
    if isinstance(value, float):
        return value, value
    if not isinstance(value, bool) and isinstance(value, int):
        factor = float(value)
        return factor, factor
    if isinstance(value, list):
        if len(value) != 2:
            raise argparse.ArgumentTypeError(
                "Invalid scale factor format. Use <factor> or <w_factor>,<h_factor>."
            )
        return float(value[0]), float(value[1])
    if not isinstance(value, str):
        raise argparse.ArgumentTypeError(
            "Invalid scale factor format. Use <factor> or <w_factor>,<h_factor>."
        )

    parts = [part.strip() for part in value.split(",") if part.strip()]
    if len(parts) == 1:
        factor = float(parts[0])
        return factor, factor
    if len(parts) == 2:
        return float(parts[0]), float(parts[1])
    raise argparse.ArgumentTypeError(
        "Invalid scale factor format. Use <factor> or <w_factor>,<h_factor>."
    )


def _split_choices(value: Any) -> list[str]:
    """Split a comma-separated string or a list of such strings into lowercase items."""
    raw_items = [value] if isinstance(value, str) else value
    return [item.strip().lower() for raw in raw_items for item in str(raw).split(",")]


def normalize_build_formats(value: Any) -> list[BuildFormatId]:
    if value is None:
        return list(DEFAULT_BUILD_FORMATS)

    normalized: list[BuildFormatId] = []
    for item in _split_choices(value):
        if not item:
            continue
        if item not in BUILD_FORMATS:
            raise ValueError(f"Unsupported build format: {item}")
        if item not in normalized:
            normalized.append(item)
    if not normalized:
        raise ValueError("At least one build format must be specified")
    return normalized


def normalize_cjk_locale_list(value: Any) -> list[BuiltinCJKLocaleId]:
    if value is None:
        return []

    normalized: list[BuiltinCJKLocaleId] = []
    for item in _split_choices(value):
        if not item:
            continue
        if item not in BUILTIN_CJK_LOCALES:
            raise ValueError(f"Unsupported CJK locale: {item}")
        if item not in normalized:
            normalized.append(item)
    return normalized


def require_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def require_scale_factor(value: Any, field: str) -> tuple[float, float]:
    """Parse a config.json scale factor, reporting bad input as ``ValueError``."""
    if isinstance(value, list) and (
        len(value) != 2
        or not all(
            isinstance(item, (int, float)) and not isinstance(item, bool)
            for item in value
        )
    ):
        raise ValueError(f"{field} must be a number or an array of two numbers")
    try:
        return parse_scale_factor(value)
    except (TypeError, ValueError, argparse.ArgumentTypeError) as error:
        raise ValueError(
            f"{field} must be a number or an array of two numbers"
        ) from error


def require_string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{field} must be an array of strings")
    return list(value)
