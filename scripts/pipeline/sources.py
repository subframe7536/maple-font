from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.config.base import normalize_feature_freeze
from scripts.feature.apply import prepare_designspace_features
from scripts.feature.compiler import generate_fea_string
from scripts.font_ops.designspace import (
    SourceStyle,
    materialize_prepared_source,
    prepare_designspace_source,
    read_canonical_designspace_vertical_metric,
)
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)
from scripts.utils.process import create_process_executor

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext


@dataclass(frozen=True)
class FontmakeSourceJob:
    source_path: str
    style: SourceStyle
    workspace: str
    feature_file_path: str
    issue_fea_dir: str
    font_config: ResolvedConfig
    target_width: int | None
    original_ref_width: int
    weight_mapping: dict[str, int]
    line_height: float


@dataclass(frozen=True)
class PreparedFontmakeSource:
    style: SourceStyle
    designspace_path: str
    vertical_metric: tuple[int, int]


@dataclass(frozen=True)
class FontmakeBuildContext:
    temp_path: Path
    raw_variable_dir: Path
    raw_ttf_dir: Path
    raw_otf_dir: Path
    sources: tuple[PreparedFontmakeSource, ...]
    width_transform: tuple[int, int] | None = None


def can_use_canonical_source(job: FontmakeSourceJob) -> bool:
    """Return True when build settings leave committed Designspace/UFO inputs untouched."""
    config = job.font_config
    freeze_config = normalize_feature_freeze(
        config.feature_freeze,
        config.enable_ligature,
    )
    has_no_freeze_overrides = freeze_config.get("calt") == "1" and all(
        value == "0" for tag, value in freeze_config.items() if tag != "calt"
    )
    return (
        job.target_width is None
        and job.line_height == 1
        and not config.apply_fea_file
        and not config.feature.standard_zero
        and has_no_freeze_overrides
        and config.enable_ligature
        and not config.feature.normal
        and config.infinite_arrow
        and not config.remove_tag_liga
    )


def _try_canonical_source(job: FontmakeSourceJob) -> PreparedFontmakeSource | None:
    if not can_use_canonical_source(job):
        return None
    expected_fea = generate_fea_string(
        is_italic=job.style == "italic",
        is_cn=False,
        is_normal=False,
        is_calt=True,
        enable_infinite=True,
        enable_tag=True,
        remove_italic_calt=False,
    )
    vertical_metric = read_canonical_designspace_vertical_metric(
        job.source_path,
        expected_fea,
        job.weight_mapping,
        job.font_config.family_name,
    )
    if vertical_metric is None:
        return None
    logger.debug("Reuse canonical source: %s", Path(job.source_path).name)
    return PreparedFontmakeSource(
        job.style,
        str(Path(job.source_path).resolve()),
        vertical_metric,
    )


def build_fontmake_source_job(job: FontmakeSourceJob) -> PreparedFontmakeSource:
    set_log_task("prepare")
    canonical = _try_canonical_source(job)
    if canonical is not None:
        return canonical

    logger.debug("Prepare source: %s", Path(job.source_path).name)
    prepared = prepare_designspace_source(
        job.source_path,
        job.style,
        target_width=job.target_width,
        original_ref_width=job.original_ref_width,
        weight_mapping=job.weight_mapping,
        line_height=job.line_height,
        family_name=job.font_config.family_name,
    )
    prepare_designspace_features(
        job.font_config,
        prepared.designspace,
        issue_fea_dir=job.issue_fea_dir,
        is_italic=job.style == "italic",
        fea_path=job.feature_file_path,
    )
    return PreparedFontmakeSource(
        job.style,
        str(materialize_prepared_source(prepared, job.workspace)),
        prepared.vertical_metric,
    )


def prepare_fontmake_sources(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    executor: Executor | None = None,
) -> FontmakeBuildContext:
    """Prepare committed Designspace/UFO sources for later format tasks."""
    started_at = log_task(TaskName.PREPARE, "Prepare font sources")
    source_dir = Path(runtime_context.src_dir)
    temp_path = Path(runtime_context.output_dir) / "temp" / "fontmake"
    raw_variable_dir = temp_path / "variable"
    raw_ttf_dir = temp_path / "ttf"
    raw_otf_dir = temp_path / "otf"
    source_specs: tuple[tuple[Path, SourceStyle], ...] = (
        (source_dir / "MapleMono.designspace", "regular"),
        (source_dir / "MapleMono-Italic.designspace", "italic"),
    )

    shutil.rmtree(temp_path, ignore_errors=True)
    temp_path.mkdir(parents=True)
    target_width = (
        font_config.get_target_width() if font_config.get_width_name() else None
    )
    jobs = [
        FontmakeSourceJob(
            source_path=str(source_path),
            style=style,
            workspace=str(temp_path / "prepared" / style),
            feature_file_path=runtime_context.feature_file_path(style == "italic"),
            issue_fea_dir=runtime_context.output_dir,
            font_config=font_config,
            target_width=target_width,
            original_ref_width=font_config.glyph_width,
            weight_mapping=font_config.weight_mapping,
            line_height=font_config.line_height,
        )
        for source_path, style in source_specs
    ]
    try:
        if executor is None:
            with create_process_executor(
                max_workers=len(jobs), fallback_to_threads=True
            ) as process_executor:
                prepared_sources = tuple(
                    process_executor.map(build_fontmake_source_job, jobs)
                )
        else:
            prepared_sources = tuple(executor.map(build_fontmake_source_job, jobs))
        if font_config.line_height != 1 or font_config.get_selected_cjk_entries():
            regular_source = next(
                source for source in prepared_sources if source.style == "regular"
            )
            runtime_context.resolved_vertical_metric = regular_source.vertical_metric
    except Exception:
        shutil.rmtree(temp_path, ignore_errors=True)
        raise

    context = FontmakeBuildContext(
        temp_path,
        raw_variable_dir,
        raw_ttf_dir,
        raw_otf_dir,
        prepared_sources,
        (target_width, font_config.glyph_width) if target_width is not None else None,
    )
    log_task_complete(started_at, f"{len(prepared_sources)} sources")
    return context


__all__ = [
    "FontmakeBuildContext",
    "FontmakeSourceJob",
    "PreparedFontmakeSource",
    "build_fontmake_source_job",
    "can_use_canonical_source",
    "prepare_fontmake_sources",
]
