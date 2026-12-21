from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from scripts.cjk.assets import CJKBaseArchiveStore, static_base_dir
from scripts.cjk.builder import build_cjk_fonts, instantiate_cjk_static_from_variable
from scripts.cjk.cache import (
    has_valid_cjk_static_cache,
    has_valid_variable_base,
    variable_paths,
)
from scripts.utils.errors import CJKBaseUnavailable
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.cjk.config import CJKBuildConfig
    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.cache import StageCacheTracker

CJKStaticBaseSource = Literal[
    "local-static",
    "remote-static",
    "local-variable",
    "remote-variable",
    "source-rebuild",
]


@dataclass(frozen=True, slots=True)
class CJKStaticBaseResolution:
    static_dir: Path
    static_file_prefix: str
    source_kind: CJKStaticBaseSource


class CJKBaseResolver:
    """Prefer verified local assets before downloading or generating bases."""

    static_dir = staticmethod(static_base_dir)

    def __init__(
        self,
        runtime_context: BuildRuntimeContext | None,
        font_config: ResolvedConfig,
        executor: Executor | None = None,
        cache: StageCacheTracker | None = None,
        *,
        github_mirror: str = "github.com",
    ) -> None:
        self.font_config = font_config
        self.executor = executor
        self.cache = cache
        self.archive_store = CJKBaseArchiveStore(
            runtime_context.effective_github_mirror
            if runtime_context
            else github_mirror
        )

    def _local(
        self, entry: ResolvedCJKBuildEntry, styles: list[str] | None = None
    ) -> bool:
        if self.cache and self.cache.cjk_base(entry, styles):
            return True
        if entry.common_options.clean_cache or not entry.download_locale:
            return False
        config = entry.build_config
        verified = (
            has_valid_variable_base(config)
            if styles is None
            else has_valid_cjk_static_cache(
                config, static_base_dir(config), set(styles)
            )
        )
        if verified and self.cache:
            self.cache.cjk_base(entry, styles, rebuilt=True, official=True)
        return verified

    def _variable_archive(self, entry: ResolvedCJKBuildEntry, *, remote: bool) -> bool:
        if not self.archive_store.ensure_variable_base(entry, remote=remote):
            return False
        if self.cache:
            self.cache.cjk_base(entry, rebuilt=True, official=True)
        return True

    def _build_variable(self, entry: ResolvedCJKBuildEntry) -> None:
        source_path = build_cjk_fonts(
            entry.build_config,
            self.font_config,
            vf_only=True,
            executor=self.executor,
            github_mirror=self.archive_store.github_mirror,
            publish=False,
        )
        if self.cache:
            self.cache.cjk_base(entry, rebuilt=True, source_path=source_path)

    def resolve_variable_base(self, entry: ResolvedCJKBuildEntry) -> tuple[Path, Path]:
        paths = variable_paths(entry.build_config)
        if self._local(entry):
            return paths
        if not entry.common_options.clean_cache:
            for remote in (False, True):
                if self._variable_archive(entry, remote=remote):
                    return paths
        self._build_variable(entry)
        return paths

    def resolve_static_base(
        self, entry: ResolvedCJKBuildEntry, required_styles: list[str]
    ) -> CJKStaticBaseResolution:
        config = entry.build_config
        styles = sorted(set(required_styles))
        directory = static_base_dir(config)
        prefix = config.naming.static_file_prefix
        failures: list[str] = []
        if self._local(entry, styles):
            return CJKStaticBaseResolution(directory, prefix, "local-static")

        def instantiate(kind: CJKStaticBaseSource) -> CJKStaticBaseResolution:
            missing = (
                self.cache.missing_static_styles(entry, styles)
                if self.cache
                else styles
            )
            if missing:
                self._instantiate_static_from_variable(config, missing)
            if self.cache:
                self.cache.cjk_base(entry, styles, rebuilt=True)
            return CJKStaticBaseResolution(directory, prefix, kind)

        if not entry.common_options.clean_cache:
            for remote in (False, True):
                prefer_variable_remote = remote and len(styles) <= 4
                if prefer_variable_remote and self._variable_archive(
                    entry, remote=True
                ):
                    try:
                        return instantiate("remote-variable")
                    except Exception as error:
                        if self.cache:
                            self.cache.invalidate_variable_base(entry)
                        failures.append(f"variable archive: {error}")
                        logger.warning("Cannot instantiate CJK archive: %s", error)
                if entry.download_locale and self.archive_store.install_static_base(
                    entry.download_locale, config, styles=styles, remote=remote
                ):
                    if self.cache:
                        self.cache.cjk_base(entry, styles, rebuilt=True, official=True)
                    return CJKStaticBaseResolution(
                        directory, prefix, "remote-static" if remote else "local-static"
                    )
                if not remote and self._local(entry):
                    try:
                        return instantiate("local-variable")
                    except Exception as error:
                        if self.cache:
                            self.cache.invalidate_variable_base(entry)
                        failures.append(f"local variable: {error}")
                        logger.warning("Cannot instantiate local CJK base: %s", error)
                if not prefer_variable_remote and self._variable_archive(
                    entry, remote=remote
                ):
                    try:
                        return instantiate(
                            "remote-variable" if remote else "local-variable"
                        )
                    except Exception as error:
                        if self.cache:
                            self.cache.invalidate_variable_base(entry)
                        failures.append(f"variable archive: {error}")
                        logger.warning("Cannot instantiate CJK archive: %s", error)
        try:
            self._build_variable(entry)
            return instantiate("source-rebuild")
        except Exception as error:
            failures.append(f"source rebuild: {error}")
            raise CJKBaseUnavailable(
                f"Unable to resolve {config.locale_name} CJK base: "
                + "; ".join(failures)
            ) from error

    def _instantiate_static_from_variable(
        self, config: CJKBuildConfig, required_styles: list[str]
    ) -> None:
        instantiate_cjk_static_from_variable(
            config,
            self.font_config,
            executor=self.executor,
            required_styles=required_styles,
        )
