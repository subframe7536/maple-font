from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from os import cpu_count
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from scripts.cjk.assets import install_files
from scripts.cjk.builder.static import build_static_fonts
from scripts.cjk.cache import write_static_hash, write_variable_hash
from scripts.cjk.instances import (
    instantiate_italic_masters_from_vf,
)
from scripts.cjk.italic import (
    make_italic_master_file,
    make_italic_variable_font,
)
from scripts.cjk.outlines import detect_outline_format
from scripts.cjk.postprocess import finalize_variable_font, load_feature_variable_font
from scripts.cjk.source import (
    SourceBuildState,
    get_allowed_codepoints,
    prepare_source_masters,
    prepare_source_subset,
)
from scripts.cjk.variable import (
    get_cmap_codepoints,
    get_unicode_cmap,
    merge_masters_into_vf,
    weight_axis,
)
from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.utils.downloads import resolve_cached_download
from scripts.utils.errors import CJKSourceUnavailable
from scripts.utils.files import archive, write_json
from scripts.utils.hashing import hash_file, hash_json
from scripts.utils.logging import logger, set_log_task
from scripts.utils.process import SynchronousExecutor, create_process_executor

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.cjk.config import CJKBuildConfig
    from scripts.font_ops.names import FontNameConfig


@dataclass(frozen=True)
class BuildStats:
    added_glyphs: tuple[str, ...]
    added_codepoints: int


def create_font_executor(pool_size: int = 4) -> Executor:
    """Create a bounded executor for expensive font instantiation work."""
    if pool_size <= 1:
        return SynchronousExecutor()
    return create_process_executor(
        min(pool_size, 4, cpu_count() or 4),
        fallback_to_threads=True,
    )


class CJKBuilder:
    """Coordinate the shared CJK build pipeline without holding live fonts."""

    def __init__(
        self,
        config: CJKBuildConfig,
        font_config: FontNameConfig,
        executor: Executor | None = None,
        github_mirror: str = "github.com",
    ) -> None:
        self.config = config
        self.font_config = font_config
        self.process_pool = executor
        self._owns_process_pool = executor is None
        self.github_mirror = github_mirror
        self.regular_output = config.output.dir / config.output.regular_variable
        self.italic_output = config.output.dir / config.output.italic_variable

    def _resolve_source(self) -> None:
        source = self.config.source
        path = Path(source.path)
        download = source.download
        marker = path.with_name(f".{path.name}.origin")
        origin = (
            hash_json([download.url, download.path_in_archive]) if download else None
        )

        def validate(candidate: Path) -> None:
            font = TTFont(candidate, lazy=True)
            try:
                if "fvar" not in font:
                    raise ValueError(f"Source font must be variable: {candidate}")
                available = {axis.axisTag for axis in font["fvar"].axes}
                required = {
                    axis for location in source.masters.values() for axis in location
                }
                if not required.issubset(available):
                    raise ValueError(
                        f"Missing CJK source axes: {sorted(required - available)}"
                    )
                detect_outline_format(font, candidate)
            finally:
                font.close()

        expected_sha256 = (
            download.sha256.lower() if download and download.sha256 else None
        )
        # Adopt a legacy local file once, without claiming it was downloaded.
        # Subsequent reuse requires both the configured origin and file digest.
        recorded = (
            marker.read_text(encoding="utf-8", errors="replace")
            if download and marker.is_file()
            else None
        )
        legacy = recorded is None or recorded == origin
        local_digest = hash_file(path) if download and path.is_file() else None
        matches = False
        if path.is_file() and download and recorded and not legacy:
            try:
                data = json.loads(recorded)
            except ValueError:
                data = None
            matches = (
                isinstance(data, dict)
                and data.get("origin") == origin
                and data.get("sha256") == local_digest
            )
        sha256_ok = expected_sha256 is None or local_digest == expected_sha256

        if path.is_file() and (not download or ((legacy or matches) and sha256_ok)):
            try:
                validate(path)
            except Exception:
                if not download:
                    raise
                logger.warning("Refreshing invalid CJK source: %s", path)
            else:
                if origin and legacy:
                    try:
                        write_json(
                            marker,
                            {
                                "origin": origin,
                                "sha256": local_digest,
                                "adopted": True,
                            },
                            atomic=True,
                        )
                    except OSError as error:
                        logger.warning("Cannot record CJK source origin: %s", error)
                return
        if not download or not origin:
            raise FileNotFoundError(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / path.name
            resolve_cached_download(
                "CJK source font",
                staged,
                download.url,
                self.github_mirror,
                path_in_archive=download.path_in_archive,
            )
            actual_sha256 = hash_file(staged)
            if expected_sha256 is not None and actual_sha256 != expected_sha256:
                raise ValueError(
                    f"CJK source SHA-256 mismatch: expected {expected_sha256}, "
                    f"got {actual_sha256}"
                )
            validate(staged)
            write_json(
                Path(tmp) / marker.name,
                {"origin": origin, "sha256": actual_sha256, "adopted": False},
            )
            install_files(Path(tmp), [path, marker])

    def build(self, vf_only: bool = False, *, publish: bool = True) -> None:
        task = self.config.locale_name.lower()
        set_log_task(task)
        logger.debug("Build CJK fonts")
        try:
            self._resolve_source()
        except FileNotFoundError as error:
            raise CJKSourceUnavailable(str(error)) from error
        if self.process_pool is None:
            self.process_pool = create_font_executor(
                getattr(self.font_config, "pool_size", 4)
            )
        try:
            self.config.output.dir.mkdir(parents=True, exist_ok=True)
            regular_font, source_state = self._build_regular_variable_font()
            try:
                italic_font = self._build_italic_variable_font(source_state)
                try:
                    self._write_variable_outputs(regular_font, italic_font)
                finally:
                    italic_font.close()
            finally:
                regular_font.close()

            if publish:
                self._write_variable_artifacts()

            if vf_only:
                logger.debug("Skip CJK static font generation because --vf-only is set")
                return

            logger.info(f"Instantiate {self.config.locale_name} static fonts")
            static_dir = build_static_fonts(
                self.config, self.font_config, self._require_process_pool()
            )
            if publish:
                self._write_static_artifacts(static_dir)
            logger.debug("CJK build complete")
        finally:
            shutil.rmtree(self.config.temp_dir, ignore_errors=True)
            if self._owns_process_pool and self.process_pool is not None:
                self.process_pool.shutdown(wait=True, cancel_futures=True)
                self.process_pool = None

    def _require_process_pool(self) -> Executor:
        if self.process_pool is None:
            raise RuntimeError("CJKBuilder process pool is not initialized")
        return self.process_pool

    def _prepare_source_build_state(
        self,
        feature_font: TTFont,
    ) -> tuple[SourceBuildState, set[str]]:
        base_codepoints = get_cmap_codepoints(feature_font)
        protected_glyphs = set(get_unicode_cmap(feature_font).values())

        source_font = TTFont(self.config.source.path, lazy=True)
        try:
            if "fvar" not in source_font:
                raise ValueError(
                    f"Source font must be variable: {self.config.source.path}"
                )
            outline_format = detect_outline_format(
                source_font,
                self.config.source.path,
            )
            source_codepoints = get_cmap_codepoints(source_font)
            keep_codepoints = get_allowed_codepoints(source_font, self.config)
        finally:
            source_font.close()

        if outline_format == "cff2":
            logger.debug("Convert CFF2 source masters to glyf TTF")
        logger.debug("CJK source Unicode count: count=%s", len(source_codepoints))
        logger.debug("CJK selected Unicode count: count=%s", len(keep_codepoints))

        subset_path = self.config.temp_dir / (
            "source-subset.otf" if outline_format == "cff2" else "source-subset.ttf"
        )
        logger.debug(
            "Subset CJK source font: source=%s, selected_unicodes=%s, output=%s",
            self.config.source.path,
            len(keep_codepoints),
            subset_path,
        )
        removed = prepare_source_subset(
            self.config.source.path,
            keep_codepoints,
            base_codepoints,
            self.config,
            subset_path,
        )
        logger.debug(
            "Removed base and feature Unicode values from CJK subset: count=%s", removed
        )
        logger.debug(
            "CJK source subset ready: output=%s, removed_unicodes=%s",
            subset_path,
            removed,
        )

        master_paths = prepare_source_masters(
            subset_path,
            self.config,
            self._require_process_pool(),
            feature_font.table("head").unitsPerEm,
            outline_format,
        )
        return (
            SourceBuildState(
                outline_format=outline_format,
                subset_path=subset_path,
                source_codepoints=source_codepoints,
                keep_codepoints=keep_codepoints,
                master_paths=master_paths,
            ),
            protected_glyphs,
        )

    def _build_regular_variable_font(self) -> tuple[TTFont, SourceBuildState]:
        logger.info("Build regular CJK variable font")
        feature_font = load_feature_variable_font(self.config.feature_font_path)
        try:
            source_state, protected_glyphs = self._prepare_source_build_state(
                feature_font
            )
            stats = self._merge_master_paths(feature_font, source_state.master_paths)
            self._log_build_stats("Regular", stats)
            finalize_variable_font(
                feature_font,
                set(stats.added_glyphs),
                protected_glyphs,
                "Regular",
                self.config,
                self.font_config,
            )
            logger.debug(
                "Regular CJK base font: glyphs=%s, unicodes=%s",
                len(feature_font.getGlyphOrder()),
                len(get_cmap_codepoints(feature_font)),
            )
            logger.debug("Regular CJK variable font ready")
            return feature_font, source_state
        except Exception:
            feature_font.close()
            raise

    def _build_italic_variable_font(self, source_state: SourceBuildState) -> TTFont:
        logger.info("Build italic CJK variable font")
        feature_font = load_feature_variable_font(self.config.feature_font_path)
        try:
            protected_glyphs = set(get_unicode_cmap(feature_font).values())
            feature_axis = weight_axis(feature_font)
            if feature_axis is None:
                raise ValueError("Feature font is missing wght axis")
            feature_masters = {
                100: {"wght": float(feature_axis.minValue)},
                400: {"wght": float(feature_axis.defaultValue)},
                800: {"wght": float(feature_axis.maxValue)},
            }
            feature_master_paths = instantiate_italic_masters_from_vf(
                self.config.feature_font_path,
                self.config.temp_dir / "feature-italic-masters",
                feature_masters,
                self._require_process_pool(),
                self.config.transform.italic_angle,
                self.config.locale_name.lower(),
            )
            logger.debug("Italic feature masters ready")
            italic_font = make_italic_variable_font(
                feature_font,
                self.config.transform.italic_angle,
                self.config.temp_dir,
                self._require_process_pool(),
                feature_master_paths,
                masters_are_italic=True,
            )
        except Exception:
            feature_font.close()
            raise

        try:
            italic_master_paths = self._build_source_italic_master_paths(
                source_state.master_paths
            )
            logger.debug("Italic source masters ready")
            stats = self._merge_master_paths(italic_font, italic_master_paths)
            self._log_build_stats("Italic", stats)
            finalize_variable_font(
                italic_font,
                set(stats.added_glyphs),
                protected_glyphs,
                "Italic",
                self.config,
                self.font_config,
                is_italic=True,
            )
            logger.debug(
                "Italic CJK base font: glyphs=%s, unicodes=%s",
                len(italic_font.getGlyphOrder()),
                len(get_cmap_codepoints(italic_font)),
            )
            logger.debug("Italic CJK variable font ready")
            return italic_font
        except Exception:
            italic_font.close()
            raise

    def _build_source_italic_master_paths(
        self,
        source_master_paths: tuple[Path, Path, Path],
    ) -> tuple[Path, Path, Path]:
        italic_master_dir = self.config.temp_dir / "source-italic-masters"
        italic_master_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("Create italic source masters: output_dir=%s", italic_master_dir)
        italic_master_paths = (
            italic_master_dir / "source-italic-min-master.ttf",
            italic_master_dir / "source-italic-regular-master.ttf",
            italic_master_dir / "source-italic-max-master.ttf",
        )
        futures = []
        for source_path, output_path in zip(
            source_master_paths, italic_master_paths, strict=False
        ):
            futures.append(
                self._require_process_pool().submit(
                    make_italic_master_file,
                    str(source_path),
                    str(output_path),
                    self.config.transform.italic_angle,
                )
            )
        for future in futures:
            future.result()
        logger.debug("Italic source masters created: output_dir=%s", italic_master_dir)
        return italic_master_paths

    def _merge_master_paths(
        self,
        base_font: TTFont,
        master_paths: tuple[Path, Path, Path],
    ) -> BuildStats:
        masters = [
            load_font(master_path, decompile=True) for master_path in master_paths
        ]
        try:
            added, added_codepoints = merge_masters_into_vf(
                base_font,
                masters[0],
                masters[1],
                masters[2],
            )
            return BuildStats(
                added_glyphs=tuple(added),
                added_codepoints=added_codepoints,
            )
        finally:
            for master in masters:
                master.close()

    def _log_build_stats(self, label: str, stats: BuildStats) -> None:
        logger.debug(
            "%s CJK merge results: glyphs_added=%s, unicodes_added=%s",
            label,
            len(stats.added_glyphs),
            stats.added_codepoints,
        )

    def _write_variable_outputs(
        self, regular_font: TTFont, italic_font: TTFont
    ) -> None:
        with TemporaryDirectory(dir=self.config.output.dir) as tmp:
            save_font_atomic(regular_font, Path(tmp) / self.regular_output.name)
            save_font_atomic(italic_font, Path(tmp) / self.italic_output.name)
            install_files(Path(tmp), [self.regular_output, self.italic_output])
        logger.info("Saved CJK variable font to %s", self.regular_output)
        logger.info("Saved CJK variable font to %s", self.italic_output)

    def _write_variable_artifacts(self) -> None:
        archive_path = self.config.output.dir / self.config.output.variable_archive_name
        variable_names = {
            self.config.output.regular_variable,
            self.config.output.italic_variable,
        }
        logger.debug("Archive CJK variable fonts: path=%s", archive_path)
        archive(
            str(self.config.output.dir),
            str(archive_path),
            lambda path: Path(path).name in variable_names,
        )
        write_variable_hash(self.config)
        logger.debug("CJK variable font archive ready: path=%s", archive_path)

    def _write_static_artifacts(self, static_dir: Path) -> None:
        archive_path = self.config.output.dir / self.config.output.archive_name
        logger.debug("Archive CJK static fonts: path=%s", archive_path)
        archive(
            str(static_dir),
            str(archive_path),
            lambda path: path.endswith(".ttf"),
        )
        write_static_hash(self.config, static_dir)
        logger.debug("CJK static font archive ready: path=%s", archive_path)
