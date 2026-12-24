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
    CJKBaseCacheStore,
    local_variable_base_key,
    resolve_cjk_base_state,
    static_base_cache_name,
    static_base_cache_prefix,
    static_base_style_key,
    variable_base_cache_name,
    variable_paths,
)
from scripts.utils.downloads import github_host
from scripts.utils.errors import CJKBaseUnavailable
from scripts.utils.logging import logger

if TYPE_CHECKING:
    from collections.abc import Callable
    from concurrent.futures import Executor
    from pathlib import Path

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


def _all_exist_nonempty(paths: list[Path]) -> bool:
    return bool(paths) and all(
        path.is_file() and path.stat().st_size > 0 for path in paths
    )


class CJKBaseResolver:
    """Prefer verified local assets before downloading or generating bases.

    A local base is usable when it matches the published digest, or when its
    content-based input identity matches the record in ``fonts/build-cache.json``.
    """

    def __init__(
        self,
        cfg: ResolvedConfig,
        executor: Executor | None = None,
        cache: CJKBaseCacheStore | None = None,
    ) -> None:
        self.font_config = cfg
        self.executor = executor
        self.cache = cache
        self.archive_store = CJKBaseArchiveStore(
            github_host(cfg.github_mirror),
            on_before_replace=self._invalidate_before_replace,
        )

    def _invalidate_before_replace(
        self, names: list[str], prefixes: tuple[str, ...]
    ) -> None:
        if self.cache is not None:
            self.cache.invalidate_records(names, prefixes=prefixes)

    def _local(
        self, entry: ResolvedCJKBuildEntry, styles: list[str] | None = None
    ) -> bool:
        if entry.common_options.clean_cache:
            return False
        mode: Literal["static", "variable"] = "variable" if styles is None else "static"
        return resolve_cjk_base_state(entry, mode, styles or (), self.cache).ready

    def _variable_archive(self, entry: ResolvedCJKBuildEntry, *, remote: bool) -> bool:
        return self.archive_store.ensure_variable_base(entry, remote=remote)

    def _build_variable(self, entry: ResolvedCJKBuildEntry) -> None:
        config = entry.build_config
        vf_name = variable_base_cache_name(config)
        before_key: str | None = None
        before_feature: str | None = None
        before_code: str | None = None
        if self.cache is not None:
            before_code = self.cache.memo.code_digest(refresh=True)
            before_key = local_variable_base_key(
                config, memo=self.cache.memo, refresh=True
            )
            before_feature = self.cache.memo.file_digest(config.feature_font_path)
        self._invalidate_before_replace([vf_name], (static_base_cache_prefix(config),))
        source_path = build_cjk_fonts(
            config,
            self.font_config,
            vf_only=True,
            executor=self.executor,
            github_mirror=self.archive_store.github_mirror,
            publish=False,
        )
        paths = list(variable_paths(config))
        if self.cache is None or not _all_exist_nonempty(paths):
            return
        after_code = self.cache.memo.code_digest(refresh=True)
        after_key = local_variable_base_key(
            config, memo=self.cache.memo, source_path=source_path, refresh=True
        )
        after_feature = self.cache.memo.file_digest(config.feature_font_path)
        if after_key is None or after_code != before_code:
            logger.warning(
                "Skip caching %s CJK variable base: inputs changed during build",
                config.locale_name,
            )
            return
        if before_key is not None:
            if after_key != before_key:
                logger.warning(
                    "Skip caching %s CJK variable base: inputs changed during build",
                    config.locale_name,
                )
                return
        elif config.source.download is None or (
            before_feature is None or after_feature != before_feature
        ):
            logger.warning(
                "Skip caching %s CJK variable base: inputs changed during build",
                config.locale_name,
            )
            return
        self.cache.persist_records({vf_name: before_key or after_key}, {vf_name: paths})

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
        self,
        entry: ResolvedCJKBuildEntry,
        styles: list[str],
        *,
        force: bool = False,
        vf_identity: str | None = None,
    ) -> list[str]:
        """Styles that must be instantiated again from the variable pair."""
        if (
            force
            or entry.common_options.clean_cache
            or self.cache is None
            or not self.cache.enabled
            or vf_identity is None
        ):
            return styles
        config = entry.build_config
        static_dir = static_base_dir(config)
        prefix = config.naming.static_file_prefix
        missing: list[str] = []
        for style in styles:
            expected = static_base_style_key(
                config, style, vf_identity, memo=self.cache.memo
            )
            if expected is None or not self.cache.has_valid(
                static_base_cache_name(config, style),
                expected,
                [static_dir / f"{prefix}-{style}.ttf"],
            ):
                missing.append(style)
        return missing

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
        vf_state = resolve_cjk_base_state(entry, "variable", (), self.cache)
        vf_identity = vf_state.identity if vf_state.ready else None
        missing = self._missing_static_styles(
            entry, styles, force=force, vf_identity=vf_identity
        )
        if missing:
            before_code: str | None = None
            before_feature: str | None = None
            before_style_keys: dict[str, str] = {}
            if self.cache is not None and vf_identity is not None:
                before_code = self.cache.memo.code_digest(refresh=True)
                before_feature = self.cache.memo.file_digest(
                    config.feature_font_path, refresh=True
                )
                for style in missing:
                    key = static_base_style_key(
                        config, style, vf_identity, memo=self.cache.memo
                    )
                    if key is not None:
                        before_style_keys[style] = key
            self._invalidate_before_replace(
                [static_base_cache_name(config, style) for style in missing], ()
            )
            instantiate_cjk_static_from_variable(
                config,
                self.font_config,
                executor=self.executor,
                required_styles=missing,
            )
            if self.cache is not None and vf_identity is not None:
                after_code = self.cache.memo.code_digest(refresh=True)
                after_feature = self.cache.memo.file_digest(
                    config.feature_font_path, refresh=True
                )
                after_vf_state = resolve_cjk_base_state(
                    entry, "variable", (), self.cache
                )
                if (
                    after_code != before_code
                    or after_feature != before_feature
                    or not after_vf_state.ready
                    or after_vf_state.identity != vf_identity
                ):
                    logger.warning(
                        "Skip caching %s CJK static base: inputs changed during build",
                        config.locale_name,
                    )
                else:
                    static_dir = static_base_dir(config)
                    prefix = config.naming.static_file_prefix
                    records: dict[str, str] = {}
                    files: dict[str, list[Path]] = {}
                    for style in missing:
                        path = static_dir / f"{prefix}-{style}.ttf"
                        if not path.is_file() or path.stat().st_size == 0:
                            continue
                        style_key = before_style_keys.get(style)
                        if style_key is not None:
                            record_name = static_base_cache_name(config, style)
                            records[record_name] = style_key
                            files[record_name] = [path]
                    if records:
                        self.cache.persist_records(records, files)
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
