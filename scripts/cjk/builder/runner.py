from __future__ import annotations

import shutil
from dataclasses import dataclass
from os import cpu_count
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from scripts.cjk.archive import (
    write_static_hash,
    write_variable_hash,
)
from scripts.cjk.assets import install_files
from scripts.cjk.builder.static import build_static_fonts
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
    resolve_source_font,
)
from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.font_ops.variable import (
    get_cmap_codepoints,
    get_unicode_cmap,
    merge_masters_into_vf,
    weight_axis,
)
from scripts.utils.errors import CJKSourceUnavailable
from scripts.utils.files import archive
from scripts.utils.logging import TaskName, log_task, logger
from scripts.utils.process import SynchronousExecutor, create_process_executor, is_ci

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from concurrent.futures import Executor

    from scripts.cjk.config.models import CJKBuildConfig
    from scripts.font_ops.names import FontNameConfig


@dataclass(frozen=True)
class BuildStats:
    added_glyphs: tuple[str, ...]
    added_codepoints: int


def _resolve_cjk_pool_size(font_config: FontNameConfig) -> int:
    # Keep CJK builds single-worker in CI to avoid runner OOM on large locales.
    if is_ci():
        return 1
    configured = getattr(font_config, "pool_size", 4)
    if configured <= 1:
        return 1
    return min(max(configured, 8), cpu_count() or configured)


def create_font_executor(pool_size: int = 8) -> Executor:
    """Create a bounded executor for expensive font instantiation work."""
    if pool_size <= 1:
        return SynchronousExecutor()
    return create_process_executor(
        min(pool_size, cpu_count() or pool_size),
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
        *,
        before_replace_variable: Callable[[], None] | None = None,
    ) -> None:
        self.config = config
        self.font_config = font_config
        self.process_pool = executor
        self._owns_process_pool = executor is None
        self.github_mirror = github_mirror
        self.before_replace_variable = before_replace_variable
        self._feature_font_path = config.feature_font_path
        self.regular_output = config.output.dir / config.output.regular_variable
        self.italic_output = config.output.dir / config.output.italic_variable

    def _resolve_source(self) -> Path:
        source = self.config.source
        axes = {axis for location in source.masters.values() for axis in location}
        return resolve_source_font(source, self.github_mirror, required_axes=axes)

    def _stage_inputs(self, source_path: Path) -> Path:
        """Copy mutable input files into temp_dir so every build phase reads one snapshot."""
        inputs_dir = self.config.temp_dir / "inputs"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        staged_feature = inputs_dir / self.config.feature_font_path.name
        shutil.copyfile(self.config.feature_font_path, staged_feature)
        self._feature_font_path = staged_feature
        if self.config.source.download is not None:
            return source_path
        staged_source = inputs_dir / source_path.name
        shutil.copyfile(source_path, staged_source)
        return staged_source

    def build(self, vf_only: bool = False, *, publish: bool = True) -> Path:
        logger.debug("Build CJK fonts")
        try:
            source_path = self._resolve_source()
        except FileNotFoundError as error:
            raise CJKSourceUnavailable(str(error)) from error
        if self.process_pool is None:
            self.process_pool = create_font_executor(
                _resolve_cjk_pool_size(self.font_config)
            )
        try:
            self.config.output.dir.mkdir(parents=True, exist_ok=True)
            build_source = self._stage_inputs(source_path)
            regular_font, source_state = self._build_regular_variable_font(build_source)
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
                return source_path

            log_task(TaskName.CJK, task_label=self.config.locale_name.lower()).info(
                f"Instantiate {self.config.locale_name} static fonts"
            )
            static_dir = build_static_fonts(
                self.config, self.font_config, self._require_process_pool()
            )
            if publish:
                self._write_static_artifacts(static_dir)
            logger.debug("CJK build complete")
            return source_path
        finally:
            self._feature_font_path = self.config.feature_font_path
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
        source_path: Path,
    ) -> tuple[SourceBuildState, set[str]]:
        base_codepoints = get_cmap_codepoints(feature_font)
        protected_glyphs = set(get_unicode_cmap(feature_font).values())

        source_font = TTFont(source_path, lazy=True)
        try:
            if "fvar" not in source_font:
                raise ValueError(f"Source font must be variable: {source_path}")
            outline_format = detect_outline_format(
                source_font,
                source_path,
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
            source_path,
            len(keep_codepoints),
            subset_path,
        )
        removed = prepare_source_subset(
            source_path,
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

    def _build_regular_variable_font(
        self, source_path: Path
    ) -> tuple[TTFont, SourceBuildState]:
        log_task(TaskName.CJK, task_label=self.config.locale_name.lower()).info(
            "Build regular CJK variable font"
        )
        feature_font = load_feature_variable_font(self._feature_font_path)
        try:
            source_state, protected_glyphs = self._prepare_source_build_state(
                feature_font, source_path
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
        log_task(TaskName.CJK, task_label=self.config.locale_name.lower()).info(
            "Build italic CJK variable font"
        )
        italic_master_paths, italic_master_futures = (
            self._submit_source_italic_master_paths(source_state.master_paths)
        )
        feature_font = load_feature_variable_font(self._feature_font_path)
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
                self._feature_font_path,
                self.config.temp_dir / "feature-italic-masters",
                feature_masters,
                self._require_process_pool(),
                self.config.transform.italic_angle,
            )
            logger.debug("Italic feature masters ready")
            italic_font = make_italic_variable_font(
                feature_font,
                self.config.transform.italic_angle,
                feature_master_paths,
            )
        except Exception:
            for future in italic_master_futures:
                future.cancel()
            feature_font.close()
            raise

        try:
            for future in italic_master_futures:
                future.result()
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

    def _submit_source_italic_master_paths(
        self,
        source_master_paths: tuple[Path, Path, Path],
    ) -> tuple[tuple[Path, Path, Path], list]:
        italic_master_dir = self.config.temp_dir / "source-italic-masters"
        italic_master_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("Create italic source masters: output_dir=%s", italic_master_dir)
        italic_master_paths = (
            italic_master_dir / "source-italic-min-master.ttf",
            italic_master_dir / "source-italic-regular-master.ttf",
            italic_master_dir / "source-italic-max-master.ttf",
        )
        futures = [
            self._require_process_pool().submit(
                make_italic_master_file,
                str(source_path),
                str(output_path),
                self.config.transform.italic_angle,
            )
            for source_path, output_path in zip(
                source_master_paths, italic_master_paths, strict=False
            )
        ]
        return italic_master_paths, futures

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
            if self.before_replace_variable is not None:
                self.before_replace_variable()
            install_files(Path(tmp), [self.regular_output, self.italic_output])
        log_task(TaskName.CJK, task_label=self.config.locale_name.lower()).info(
            "Saved CJK variable font to %s", self.regular_output
        )
        log_task(TaskName.CJK, task_label=self.config.locale_name.lower()).info(
            "Saved CJK variable font to %s", self.italic_output
        )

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


def instantiate_cjk_static_from_variable(
    config: CJKBuildConfig,
    font_config: FontNameConfig,
    executor: Executor | None = None,
    required_styles: Collection[str] | None = None,
) -> Path:
    """Instantiate a static base from already-generated CJK variable fonts."""
    owns_executor = executor is None
    process_pool = executor or create_font_executor(_resolve_cjk_pool_size(font_config))
    try:
        return build_static_fonts(config, font_config, process_pool, required_styles)
    finally:
        if owns_executor:
            process_pool.shutdown(wait=True, cancel_futures=True)


def build_cjk_fonts(
    build_config: CJKBuildConfig,
    name_config: FontNameConfig,
    vf_only: bool = False,
    executor: Executor | None = None,
    github_mirror: str = "github.com",
    *,
    publish: bool = True,
    before_replace_variable: Callable[[], None] | None = None,
) -> Path:
    """Build CJK fonts and return the source path used."""
    return CJKBuilder(
        build_config,
        name_config,
        executor,
        github_mirror,
        before_replace_variable=before_replace_variable,
    ).build(vf_only=vf_only, publish=publish)
