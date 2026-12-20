from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


@dataclass(frozen=True)
class CJKStaticMergeJob:
    entry: ResolvedCJKBuildEntry
    style_compact: str
    core_path: str
    cjk_base_path: str
    output_dir: str
    font_config: ResolvedConfig
    runtime_context: BuildRuntimeContext
    locale_suffix: str
    autohint_params: dict[str, Any] | None = None


@dataclass(frozen=True)
class CJKStaticBaseProfile:
    output_locale: str
    base_dir: str
    family_name_compact: str
    font_config: ResolvedConfig


@dataclass(frozen=True)
class CJKStaticInstanceJob:
    entry: ResolvedCJKBuildEntry
    input_path: str
    output_dir: str
    coordinate: float
    style_compact: str
    font_config: ResolvedConfig
    runtime_context: BuildRuntimeContext
    locale_suffix: str
