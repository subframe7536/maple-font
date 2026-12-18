from __future__ import annotations

from typing import TYPE_CHECKING

from scripts.cjk.builder.runner import (
    BuildStats,
    CJKBuilder,
    create_font_executor,
)
from scripts.cjk.cache import write_static_hash

if TYPE_CHECKING:
    from collections.abc import Collection
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.cjk.config import CJKBuildConfig
    from scripts.font_ops.names import FontNameConfig


def instantiate_cjk_static_from_variable(
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    executor: Executor | None = None,
    required_styles: Collection[str] | None = None,
) -> Path:
    """Instantiate a static base from already-generated CJK variable fonts."""
    owns_executor = executor is None
    process_pool = executor or create_font_executor(
        getattr(font_config, "pool_size", 4)
    )
    builder = CJKBuilder(config, font_config, process_pool)
    try:
        static_dir = builder._build_static_fonts(
            (config.output.regular_variable, config.output.italic_variable),
            required_styles,
        )
        write_static_hash(config, static_dir)
        return static_dir
    finally:
        if owns_executor:
            process_pool.shutdown(wait=True, cancel_futures=True)


def build_cjk_fonts(
    build_config: CJKBuildConfig,
    name_config: FontNameConfig,
    vf_only: bool = False,
    executor: Executor | None = None,
    github_mirror: str = "github.com",
) -> None:
    """Build regular, italic, and optionally static CJK fonts."""
    CJKBuilder(build_config, name_config, executor, github_mirror).build(
        vf_only=vf_only
    )


__all__ = [
    "BuildStats",
    "CJKBuilder",
    "build_cjk_fonts",
    "create_font_executor",
    "instantiate_cjk_static_from_variable",
]
