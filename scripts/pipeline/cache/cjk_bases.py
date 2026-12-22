from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scripts.cjk.assets import static_base_dir, static_style_names
from scripts.cjk.cache import variable_paths
from scripts.pipeline.cache.identity import cjk_base_identity
from scripts.pipeline.cache.manifest import (
    CJK_BASE_SUFFIXES,
    cjk_base_stage,
    file_signature,
    output_snapshot,
    relative_cache_path,
    validated_stage_record,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig


class CJKBaseRecords:
    """Cache records of reusable CJK bases (`<locale>-<mode>-base`).

    These records describe assets under `sources/cjk/`, so they do not depend on
    the Latin build identity and survive a rebuild of the Latin fonts.
    """

    def __init__(
        self,
        font_config: ResolvedConfig,
        *,
        should_use_cache: bool,
        ensure_loaded: Callable[[], object],
        forget_stage: Callable[[str], None],
    ) -> None:
        self.font_config = font_config
        self.should_use_cache = should_use_cache
        self._ensure_loaded = ensure_loaded
        self._forget_stage = forget_stage
        self.records: dict[str, dict[str, Any]] = {}
        self._fresh: set[str] = set()
        self._resolved: set[str] = set()

    def load(
        self, stages: Mapping[str, Any], *, skip_locales: set[str] | None = None
    ) -> None:
        """Adopt base records from a cache record, optionally skipping locales."""
        skip = skip_locales or set()
        self.records = {
            name: value
            for name, value in stages.items()
            if name.endswith(CJK_BASE_SUFFIXES) and name.rsplit("-", 2)[0] not in skip
        }

    def is_official(self, entry: ResolvedCJKBuildEntry, mode: str) -> bool:
        record = self.records.get(cjk_base_stage(entry.locale_name, mode))
        return bool(record and record["key"]["inputs"].get("origin") == "official")

    def resolved_identity(
        self, entry: ResolvedCJKBuildEntry, mode: str
    ) -> dict[str, Any] | None:
        stage = cjk_base_stage(entry.locale_name, mode)
        if stage in self._resolved and (record := self.records.get(stage)):
            return record["key"]
        return None

    def resolved_variable_source_digest(
        self, entry: ResolvedCJKBuildEntry
    ) -> str | None:
        if entry.build_config.source.download is not None and (
            key := self.resolved_identity(entry, "variable")
        ):
            return key["inputs"].get("source")
        return None

    def invalidate_variable(self, entry: ResolvedCJKBuildEntry) -> None:
        stage = cjk_base_stage(entry.locale_name, "variable")
        self.records.pop(stage, None)
        self._fresh.discard(stage)
        self._resolved.discard(stage)
        self._forget_stage(stage)

    def missing_static_styles(
        self, entry: ResolvedCJKBuildEntry, styles: list[str]
    ) -> list[str]:
        """Only extend a locally generated set from the same variable pair."""
        key = cjk_base_identity(
            self.font_config,
            entry,
            "static",
            official_variable=self.is_official(entry, "variable"),
            source_digest=self.resolved_variable_source_digest(entry),
        )
        previous = self.records.get(key["stage"])
        if not previous or previous["key"] != key or entry.common_options.clean_cache:
            return styles
        config = entry.build_config
        files = previous["snapshot"]["files"]
        missing = []
        for style in styles:
            path = (
                static_base_dir(config)
                / f"{config.naming.static_file_prefix}-{style}.ttf"
            )
            name = relative_cache_path(config.output.dir, path)
            if (
                not path.is_file()
                or not path.stat().st_size
                or path.is_symlink()
                or file_signature(path) != files.get(name)
            ):
                missing.append(style)
        return missing

    def validate_or_record(
        self,
        entry: ResolvedCJKBuildEntry,
        styles: list[str] | None = None,
        *,
        rebuilt: bool = False,
        official: bool = False,
        source_path: Path | None = None,
    ) -> bool:
        """Validate or record a base relative to its configured asset directory."""
        self._ensure_loaded()
        config = entry.build_config
        root = config.output.dir
        mode = "static" if styles is not None else "variable"
        stage = cjk_base_stage(entry.locale_name, mode)
        previous = self.records.get(stage)
        if not rebuilt and previous:
            official = previous["key"]["inputs"].get("origin") == "official"
        source_digest = None
        if rebuilt and config.source.download is not None:
            if source_path is not None:
                # Managed downloads return a path rooted in the verified digest.
                source_digest = source_path.parent.name
            elif mode == "static":
                source_digest = self.resolved_variable_source_digest(entry)
        key = cjk_base_identity(
            self.font_config,
            entry,
            mode,
            official=official,
            official_variable=self.is_official(entry, "variable"),
            source_digest=source_digest,
        )
        if rebuilt and official and styles is not None:
            styles = sorted(
                static_style_names(
                    static_base_dir(config), config.naming.static_file_prefix
                )
            )
        paths = (
            list(variable_paths(config))
            if styles is None
            else [
                static_base_dir(config)
                / f"{config.naming.static_file_prefix}-{style}.ttf"
                for style in styles
            ]
        )
        if rebuilt:
            if not paths or any(not p.is_file() or not p.stat().st_size for p in paths):
                raise FileNotFoundError(f"Incomplete CJK base: {stage}")
            snapshot = output_snapshot(root, stage, paths)
            new_files = snapshot["files"]
            if (
                styles is not None
                and not official
                and previous
                and previous["key"] == key
                and isinstance(new_files, dict)
            ):
                snapshot = {"files": {**previous["snapshot"]["files"], **new_files}}
            self.records[stage] = {
                "key": key,
                "snapshot": snapshot,
            }
            self._fresh.add(stage)
            self._resolved.add(stage)
            return True
        can_reuse = stage in self._fresh or (
            self.should_use_cache and not entry.common_options.clean_cache
        )
        if styles is not None and previous and previous["key"] == key:
            files = previous["snapshot"]["files"]
            names = [relative_cache_path(root, p) for p in paths]
            if can_reuse and not set(names).issubset(files):
                return False
            previous = {
                "key": key,
                "snapshot": {
                    "files": {name: files[name] for name in names if name in files}
                },
            }
        if (
            can_reuse
            and previous
            and validated_stage_record(
                root, {"stages": {stage: previous}}, stage, key, paths
            )
        ):
            self._resolved.add(stage)
            return True
        self.records.pop(stage, None)
        self._resolved.discard(stage)
        self._forget_stage(stage)
        return False
