"""Pipeline-owned CJK base identity, source priority, and incremental resolution."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from functools import partial
from os import scandir
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from scripts.cjk.archive import (
    has_valid_static_base,
    has_valid_variable_base,
    published_digest,
    variable_paths,
)
from scripts.cjk.assets import CJKBaseArchiveStore, static_base_dir
from scripts.cjk.builder.runner import (
    build_cjk_fonts,
    instantiate_cjk_static_from_variable,
)
from scripts.utils.downloads import cached_download_path, github_host
from scripts.utils.errors import CJKBaseUnavailable
from scripts.utils.hashing import hash_file, hash_json
from scripts.utils.logging import logger
from scripts.utils.version import tool_versions

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from concurrent.futures import Executor

    from scripts.cjk.config.models import CJKBuildConfig, CJKSourceConfig
    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.pipeline.cache import BuildCache

_SCRIPTS = Path(__file__).resolve().parents[3]
_SKIP_CODE_DIRS = frozenset({"__pycache__", "tests", "tests_e2e"})
CJKBaseKind = Literal["local", "archive-static", "archive-variable"]
CJKStaticBaseSource = Literal[
    "local-static",
    "remote-static",
    "local-variable",
    "remote-variable",
    "source-rebuild",
]


@dataclass(frozen=True, slots=True)
class CJKBaseState:
    """Resolved identity and readiness of an entry's upstream CJK base."""

    identity: str | None
    kind: CJKBaseKind | None
    ready: bool


@dataclass(frozen=True, slots=True)
class CJKStaticBaseResolution:
    static_dir: Path
    static_file_prefix: str
    source_kind: CJKStaticBaseSource


class CJKDigestMemo:
    """Per-build cache of expensive file and code digests."""

    def __init__(self) -> None:
        self._code_digest: str | None = None
        self._tools: dict[str, str] | None = None
        self._files: dict[Path, str | None] = {}

    def code_digest(self, *, refresh: bool = False) -> str:
        if refresh or self._code_digest is None:
            self._code_digest = base_code_digest()
        return self._code_digest

    def tools(self) -> dict[str, str]:
        if self._tools is None:
            self._tools = tool_versions("fonttools", "skia-pathops")
        return self._tools

    def file_digest(self, path: Path, *, refresh: bool = False) -> str | None:
        if refresh or path not in self._files:
            try:
                self._files[path] = hash_file(path)
            except (OSError, ValueError):
                self._files[path] = None
        return self._files[path]

    def source_digest(
        self,
        source: CJKSourceConfig,
        *,
        source_path: Path | None = None,
        refresh: bool = False,
    ) -> str | None:
        download = source.download
        if download is not None:
            cached = cached_download_path(
                source.path, download.url, download.path_in_archive, download.sha256
            )
            if cached is None or not cached.is_file() or cached.is_symlink():
                return None
            digest = self.file_digest(cached, refresh=refresh)
            if digest is None or digest != cached.parent.name:
                return None
            if download.sha256 is not None and digest != download.sha256.lower():
                return None
            return digest
        return self.file_digest(
            source.path if source_path is None else source_path, refresh=refresh
        )


def variable_base_cache_name(config: CJKBuildConfig) -> str:
    """Return the build-cache record name for a locale's variable base pair."""
    return f"cjk-base-vf:{config.locale_name.lower()}"


def static_base_cache_prefix(config: CJKBuildConfig) -> str:
    """Return the build-cache key prefix for a locale's static base styles."""
    return f"cjk-base-static:{config.locale_name.lower()}:"


def static_base_cache_name(config: CJKBuildConfig, style: str) -> str:
    """Return the build-cache record name for one static base style."""
    return f"{static_base_cache_prefix(config)}{style}"


def base_code_digest() -> str:
    """Return a deterministic SHA-256 digest of CJK base generator Python sources."""
    hasher = hashlib.sha256()
    files: list[tuple[str, Path]] = []
    for root in (_SCRIPTS / "cjk", _SCRIPTS / "font_ops"):
        if not root.is_dir():
            continue
        pending = [root]
        while pending:
            directory = pending.pop()
            with scandir(directory) as entries:
                for entry in entries:
                    if entry.name in _SKIP_CODE_DIRS:
                        continue
                    path = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif entry.is_file(follow_symlinks=False) and path.suffix == ".py":
                        files.append((path.relative_to(_SCRIPTS).as_posix(), path))
    for rel, path in sorted(files):
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(bytes.fromhex(hash_file(path)))
    return hasher.hexdigest()


def local_variable_base_key(
    config: CJKBuildConfig,
    *,
    memo: CJKDigestMemo | None = None,
    source_path: Path | None = None,
    refresh: bool = False,
) -> str | None:
    """Return the local-source identity key for a CJK variable base pair."""
    active = CJKDigestMemo() if memo is None else memo
    source_digest = active.source_digest(
        config.source, source_path=source_path, refresh=refresh
    )
    feature_digest = active.file_digest(config.feature_font_path, refresh=refresh)
    if source_digest is None or feature_digest is None:
        return None
    download = config.source.download
    payload = {
        "locale_name": config.locale_name,
        "source": {
            "sha256": source_digest,
            "masters": {
                str(weight): dict(axes)
                for weight, axes in sorted(config.source.masters.items())
            },
            "drop_tables": list(config.source.drop_tables),
            "download": (
                {
                    "url": download.url,
                    "path_in_archive": download.path_in_archive,
                    "sha256": download.sha256,
                }
                if download is not None
                else None
            ),
        },
        "unicode": {
            "ranges": [list(pair) for pair in config.unicode.ranges],
            "filter_encoding": config.unicode.filter_encoding,
            "exclude_feature_codepoints": config.unicode.exclude_feature_codepoints,
        },
        "transform": asdict(config.transform),
        "naming": asdict(config.naming),
        "metrics": {
            "hhea": config.hhea_metrics,
            "os2": config.os2_metrics,
            "post": config.post_metrics,
        },
        "feature_font_sha256": feature_digest,
        "code_sha256": active.code_digest(),
        "tools": active.tools(),
    }
    return f"local:{hash_json(payload)}"


def static_base_style_key(
    config: CJKBuildConfig,
    style: str,
    vf_identity: str,
    *,
    memo: CJKDigestMemo | None = None,
) -> str | None:
    """Return the identity key for one static base style instantiated from a VF pair."""
    active = CJKDigestMemo() if memo is None else memo
    feature_digest = active.file_digest(config.feature_font_path)
    if feature_digest is None:
        return None
    payload = {
        "vf": vf_identity,
        "style": style,
        "locale_name": config.locale_name,
        "naming": asdict(config.naming),
        "italic_angle": config.transform.italic_angle,
        "target_advance_width": config.transform.target_advance_width,
        "feature_font_sha256": feature_digest,
        "code_sha256": active.code_digest(),
        "tools": active.tools(),
    }
    return f"static:{hash_json(payload)}"


def archive_base_key(config: CJKBuildConfig, mode: str) -> str | None:
    """Return the published-archive identity key for a preset static or variable base."""
    digest = published_digest(config, mode)
    return f"archive:{digest}" if digest else None


def _all_static_styles_valid(
    cache: BuildCache,
    memo: CJKDigestMemo,
    config: CJKBuildConfig,
    styles: list[str],
    vf_identity: str,
) -> bool:
    if not cache.enabled or not styles:
        return False
    static_dir = static_base_dir(config)
    prefix = config.naming.static_file_prefix
    for style in styles:
        expected = static_base_style_key(config, style, vf_identity, memo=memo)
        if expected is None or not cache.has_valid(
            static_base_cache_name(config, style),
            expected,
            [static_dir / f"{prefix}-{style}.ttf"],
        ):
            return False
    return True


def resolve_cjk_base_state(
    entry: ResolvedCJKBuildEntry,
    mode: Literal["static", "variable"],
    styles: Iterable[str] = (),
    cache: BuildCache | None = None,
    memo: CJKDigestMemo | None = None,
) -> CJKBaseState:
    """Single source of truth for an entry's upstream CJK base identity and readiness."""
    config = entry.build_config
    style_list = list(styles)
    active_memo = CJKDigestMemo() if memo is None else memo
    local_key = (
        local_variable_base_key(config, memo=active_memo) if cache is not None else None
    )
    local_vf_ready = (
        cache is not None
        and cache.enabled
        and local_key is not None
        and cache.has_valid(
            variable_base_cache_name(config), local_key, variable_paths(config)
        )
    )
    if mode == "variable":
        if local_vf_ready:
            return CJKBaseState(local_key, "local", True)
        if entry.download_locale:
            if has_valid_variable_base(config):
                return CJKBaseState(
                    archive_base_key(config, "variable"), "archive-variable", True
                )
            return CJKBaseState(archive_base_key(config, "variable"), None, False)
        return CJKBaseState(local_key, None, False)

    # Static priority matches CJKBaseResolver and scripts/cjk/README.md:
    # check ready static sources before falling back to an uninstantiated VF.
    if (
        local_vf_ready
        and cache is not None
        and local_key is not None
        and _all_static_styles_valid(cache, active_memo, config, style_list, local_key)
    ):
        return CJKBaseState(local_key, "local", True)

    if entry.download_locale:
        static_dir = static_base_dir(config)
        if has_valid_static_base(config, static_dir, set(style_list)):
            return CJKBaseState(
                archive_base_key(config, "static"), "archive-static", True
            )
        if has_valid_variable_base(config):
            archive_key = archive_base_key(config, "variable")
            if (
                cache is not None
                and archive_key is not None
                and _all_static_styles_valid(
                    cache, active_memo, config, style_list, archive_key
                )
            ):
                return CJKBaseState(archive_key, "archive-variable", True)
            if not local_vf_ready:
                return CJKBaseState(archive_key, "archive-variable", False)

    if local_vf_ready:
        return CJKBaseState(local_key, "local", False)
    if entry.download_locale:
        return CJKBaseState(archive_base_key(config, "static"), None, False)
    return CJKBaseState(local_key, None, False)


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
        cache: BuildCache | None = None,
        memo: CJKDigestMemo | None = None,
    ) -> None:
        self.font_config = cfg
        self.executor = executor
        self.cache = cache
        self.memo = CJKDigestMemo() if memo is None else memo
        self.archive_store = CJKBaseArchiveStore(
            github_host(cfg.github_mirror),
            on_before_replace_variable=self._invalidate_variable_records,
            on_before_replace_static=self._invalidate_static_records,
        )

    def _invalidate_variable_records(self, config: CJKBuildConfig) -> None:
        if self.cache is not None:
            self.cache.invalidate_records(
                [variable_base_cache_name(config)],
                prefixes=(static_base_cache_prefix(config),),
            )

    def _invalidate_static_records(self, config: CJKBuildConfig) -> None:
        if self.cache is not None:
            self.cache.invalidate_records(
                [], prefixes=(static_base_cache_prefix(config),)
            )

    def _local(
        self, entry: ResolvedCJKBuildEntry, styles: list[str] | None = None
    ) -> bool:
        if entry.common_options.clean_cache:
            return False
        mode: Literal["static", "variable"] = "variable" if styles is None else "static"
        return resolve_cjk_base_state(
            entry, mode, styles or (), self.cache, self.memo
        ).ready

    def _variable_archive(self, entry: ResolvedCJKBuildEntry, *, remote: bool) -> bool:
        return self.archive_store.ensure_variable_base(entry, remote=remote)

    def _build_variable(self, entry: ResolvedCJKBuildEntry) -> None:
        config = entry.build_config
        vf_name = variable_base_cache_name(config)
        before_key: str | None = None
        before_feature: str | None = None
        before_code: str | None = None
        if self.cache is not None:
            before_code = self.memo.code_digest(refresh=True)
            before_key = local_variable_base_key(config, memo=self.memo, refresh=True)
            before_feature = self.memo.file_digest(config.feature_font_path)
        self._invalidate_variable_records(config)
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
        after_code = self.memo.code_digest(refresh=True)
        after_key = local_variable_base_key(
            config, memo=self.memo, source_path=source_path, refresh=True
        )
        after_feature = self.memo.file_digest(config.feature_font_path)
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
            expected = static_base_style_key(config, style, vf_identity, memo=self.memo)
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
        vf_state = resolve_cjk_base_state(entry, "variable", (), self.cache, self.memo)
        vf_identity = vf_state.identity if vf_state.ready else None
        missing = self._missing_static_styles(
            entry, styles, force=force, vf_identity=vf_identity
        )
        if missing:
            before_code: str | None = None
            before_feature: str | None = None
            before_style_keys: dict[str, str] = {}
            if self.cache is not None and vf_identity is not None:
                before_code = self.memo.code_digest(refresh=True)
                before_feature = self.memo.file_digest(
                    config.feature_font_path, refresh=True
                )
                for style in missing:
                    key = static_base_style_key(
                        config, style, vf_identity, memo=self.memo
                    )
                    if key is not None:
                        before_style_keys[style] = key
            if self.cache is not None:
                self.cache.invalidate_records(
                    [static_base_cache_name(config, style) for style in missing]
                )
            instantiate_cjk_static_from_variable(
                config,
                self.font_config,
                executor=self.executor,
                required_styles=missing,
            )
            if self.cache is not None and vf_identity is not None:
                after_code = self.memo.code_digest(refresh=True)
                after_feature = self.memo.file_digest(
                    config.feature_font_path, refresh=True
                )
                after_vf_state = resolve_cjk_base_state(
                    entry, "variable", (), self.cache, self.memo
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
