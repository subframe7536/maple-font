from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Literal

from scripts.cjk.assets import CJKBaseArchiveStore, static_base_dir
from scripts.cjk.builder.runner import (
    build_cjk_fonts,
    instantiate_cjk_static_from_variable,
)
from scripts.cjk.cache import (
    base_code_mtime,
    has_matching_local_base_config,
    has_valid_cjk_static_cache,
    has_valid_variable_base,
    variable_paths,
)
from scripts.utils.downloads import github_host
from scripts.utils.errors import CJKBaseUnavailable
from scripts.utils.files import is_fresh
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from pathlib import Path

    from scripts.cjk.config.models import CJKBuildConfig
    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig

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


def _static_paths(config: CJKBuildConfig, styles: list[str]) -> list[Path]:
    directory = static_base_dir(config)
    prefix = config.naming.static_file_prefix
    return [directory / f"{prefix}-{style}.ttf" for style in styles]


class CJKBaseResolver:
    """Prefer verified local assets before downloading or generating bases.

    A local base is usable when it matches the published digest, or when it is
    newer than the files it was made from.
    """

    def __init__(self, cfg: ResolvedConfig, executor: Executor | None = None) -> None:
        self.font_config = cfg
        self.executor = executor
        self._code_mtime = base_code_mtime()
        self.archive_store = CJKBaseArchiveStore(github_host(cfg.github_mirror))

    def _local(
        self, entry: ResolvedCJKBuildEntry, styles: list[str] | None = None
    ) -> bool:
        if entry.common_options.clean_cache:
            return False
        config = entry.build_config
        variable = list(variable_paths(config))
        if styles is None:
            return (
                self.font_config.cache
                and has_matching_local_base_config(config)
                and is_fresh(variable, [config.feature_font_path], self._code_mtime)
            ) or (bool(entry.download_locale) and has_valid_variable_base(config))
        return (
            self.font_config.cache
            and self._local(entry)
            and is_fresh(
                _static_paths(config, styles),
                [*variable, config.feature_font_path],
                self._code_mtime,
            )
        ) or (
            bool(entry.download_locale)
            and has_valid_cjk_static_cache(config, static_base_dir(config), set(styles))
        )

    def _variable_archive(self, entry: ResolvedCJKBuildEntry, *, remote: bool) -> bool:
        return self.archive_store.ensure_variable_base(entry, remote=remote)

    def _build_variable(self, entry: ResolvedCJKBuildEntry) -> None:
        build_cjk_fonts(
            entry.build_config,
            self.font_config,
            vf_only=True,
            executor=self.executor,
            github_mirror=self.archive_store.github_mirror,
            publish=False,
        )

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

    def _missing_static_styles(
        self, entry: ResolvedCJKBuildEntry, styles: list[str], *, force: bool = False
    ) -> list[str]:
        """Styles that must be instantiated again from the variable pair."""
        config = entry.build_config
        if force or entry.common_options.clean_cache or not self.font_config.cache:
            return styles
        variable = list(variable_paths(config))
        return [
            style
            for style in styles
            if not is_fresh(
                _static_paths(config, [style]),
                [*variable, config.feature_font_path],
                self._code_mtime,
            )
        ]

    def _instantiate(
        self,
        entry: ResolvedCJKBuildEntry,
        styles: list[str],
        kind: CJKStaticBaseSource,
        *,
        force: bool = False,
    ) -> CJKStaticBaseResolution:
        """Make the static base complete by instantiating the styles it lacks."""
        config = entry.build_config
        missing = self._missing_static_styles(entry, styles, force=force)
        if missing:
            instantiate_cjk_static_from_variable(
                config,
                self.font_config,
                executor=self.executor,
                required_styles=missing,
            )
        return CJKStaticBaseResolution(
            static_base_dir(config), config.naming.static_file_prefix, kind
        )

    def _variable_sources(
        self, entry: ResolvedCJKBuildEntry
    ) -> tuple[tuple[CJKStaticBaseSource, str, Callable[[], bool]], ...]:
        """Where a variable base may come from, in order, each with a check."""
        return (
            ("local-variable", "local variable", partial(self._local, entry)),
            (
                "local-variable",
                "variable archive",
                partial(self._variable_archive, entry, remote=False),
            ),
            (
                "remote-variable",
                "variable archive",
                partial(self._variable_archive, entry, remote=True),
            ),
        )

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

        if not entry.common_options.clean_cache:
            # Order: local static, remote static, local variable, remote variable.
            for remote in (False, True):
                if entry.download_locale and self.archive_store.install_static_base(
                    entry.download_locale, config, styles=styles, remote=remote
                ):
                    return CJKStaticBaseResolution(
                        directory, prefix, "remote-static" if remote else "local-static"
                    )
            for kind, label, available in self._variable_sources(entry):
                if not available():
                    continue
                try:
                    return self._instantiate(entry, styles, kind)
                except Exception as error:
                    failures.append(f"{label}: {error}")
                    logger.warning("Cannot instantiate CJK base (%s): %s", label, error)
        try:
            self._build_variable(entry)
            return self._instantiate(entry, styles, "source-rebuild", force=True)
        except Exception as error:
            failures.append(f"source rebuild: {error}")
            raise CJKBaseUnavailable(
                f"Unable to resolve {config.locale_name} CJK base: "
                + "; ".join(failures)
            ) from error
