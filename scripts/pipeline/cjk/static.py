from __future__ import annotations

import shutil
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.cjk.instances import StaticFontCache, feature_weight_instances
from scripts.cjk.resolver import CJKBaseResolver
from scripts.cjk.static import (
    get_core_static_font_styles,
    get_static_style_name,
    postprocess_cjk_extended_static_font,
)
from scripts.font_ops.fonttools import (
    instantiate_variable_font,
    load_font,
    save_font_atomic,
)
from scripts.font_ops.hinting import autohint_static_fonts
from scripts.font_ops.merge import merge_ttfonts
from scripts.pipeline.artifacts import (
    static_output_dir,
)
from scripts.pipeline.cjk.jobs import (
    CJKStaticBaseProfile,
    CJKStaticInstanceJob,
    CJKStaticMergeJob,
)
from scripts.pipeline.cjk.variable import build_cjk_extended_variable_fonts
from scripts.utils.logging import (
    TaskName,
    log_task,
    log_task_complete,
    logger,
    set_log_task,
)
from scripts.utils.process import is_ci, run_process_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.cache import StageCacheTracker


def cjk_static_base_profiles(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    entry: ResolvedCJKBuildEntry,
) -> list[CJKStaticBaseProfile]:
    profiles: list[CJKStaticBaseProfile] = []
    should_build_nf_cjk = (
        runtime_context.is_nf_built and entry.common_options.with_nerd_font
    )
    if should_build_nf_cjk:
        nf_variant = font_config.get_nf_variant()
        nf_suffix = nf_variant.symbol
        nf_font_config = deepcopy(font_config)
        nf_font_config.identity.family_name = f"{font_config.family_name} {nf_suffix}"
        nf_font_config.identity.family_name_compact = (
            f"{font_config.family_name_compact}-{nf_suffix}"
        )
        profiles.append(
            CJKStaticBaseProfile(
                output_locale=nf_variant.cjk_directory_name(entry.locale_name),
                base_dir=runtime_context.output_nf,
                family_name_compact=f"{font_config.family_name_compact}-{nf_suffix}",
                font_config=nf_font_config,
            )
        )

    if not should_build_nf_cjk or font_config.use_cjk_both:
        profiles.append(
            CJKStaticBaseProfile(
                output_locale=entry.locale_name,
                base_dir=runtime_context.ttf_base_dir,
                family_name_compact=font_config.family_name_compact,
                font_config=font_config,
            )
        )

    return profiles


def instantiate_cjk_extended_static_fonts(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    merged_paths: tuple[Path, Path],
    target_styles: list[str] | None,
    output_locale: str | None = None,
    executor: Executor | None = None,
) -> Path:
    output_dir = static_output_dir(
        runtime_context.output_dir,
        output_locale or entry.locale_name,
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    jobs: list[CJKStaticInstanceJob] = []
    for is_italic, merged_path in ((False, merged_paths[0]), (True, merged_paths[1])):
        var_font = load_font(merged_path, decompile=True)
        try:
            instances = feature_weight_instances(var_font)
            for instance in instances:
                base_name = instance.name.replace(" ", "")
                if base_name.endswith("Italic"):
                    base_name = base_name.removesuffix("Italic") or "Regular"
                style_compact = (
                    f"{base_name}Italic" if is_italic else base_name
                ).replace("RegularItalic", "Italic")
                if target_styles and style_compact not in target_styles:
                    continue
                jobs.append(
                    CJKStaticInstanceJob(
                        entry=entry,
                        input_path=str(merged_path),
                        output_dir=str(output_dir),
                        coordinate=instance.coordinate,
                        style_compact=style_compact,
                        font_config=font_config,
                        runtime_context=runtime_context,
                        locale_suffix=output_locale or entry.locale_name,
                    )
                )
        finally:
            var_font.close()

    run_process_jobs(
        font_config.pool_size,
        instantiate_cjk_extended_static_font_job,
        jobs,
        executor,
    )

    if entry.common_options.use_hinted:
        logger.debug("Auto-hint CJK static fonts: locale=%s", entry.display_name)
        autohint_static_fonts(
            output_dir,
            font_config.ttfautohint_param,
            pool_size=font_config.pool_size,
            executor=executor,
        )

    return output_dir


def instantiate_cjk_extended_static_font_job(job: CJKStaticInstanceJob) -> None:
    set_log_task(job.entry.locale_name.lower())
    logger.debug(
        "Instantiate CJK static font: locale=%s, style=%s",
        job.entry.display_name,
        job.style_compact,
    )
    var_font = StaticFontCache.get(job.input_path)
    static_font = instantiate_variable_font(
        var_font,
        {"wght": job.coordinate},
        static=True,
        downgrade_cff2="CFF2" in var_font,
    )
    _save_cjk_static_font(static_font, job)


def merge_cached_cjk_static_font_job(job: CJKStaticMergeJob) -> None:
    set_log_task(job.entry.locale_name.lower())
    logger.debug(
        "Merge cached CJK static font: locale=%s, style=%s",
        job.entry.display_name,
        job.style_compact,
    )
    static_font = merge_ttfonts(
        base_font_path=job.core_path,
        extra_font_path=job.cjk_base_path,
        remove_extra_overlaps=True,
    )
    _save_cjk_static_font(static_font, job)


def _save_cjk_static_font(
    static_font,
    job: CJKStaticInstanceJob | CJKStaticMergeJob,
) -> None:
    try:
        postscript_name = postprocess_cjk_extended_static_font(
            static_font,
            job.entry,
            job.font_config,
            job.runtime_context,
            job.style_compact,
            job.locale_suffix,
        )
        output_path = Path(job.output_dir) / f"{postscript_name}.ttf"
        save_font_atomic(static_font, output_path)
        logger.info("Saved CJK static font to %s", output_path)
    finally:
        static_font.close()


def load_cached_cjk_static_fonts(
    cache_dir: Path,
    static_file_prefix: str,
) -> dict[str, Path]:
    cached_fonts: dict[str, Path] = {}
    if not cache_dir.is_dir():
        return cached_fonts
    for font_path in sorted(cache_dir.glob("*.ttf")):
        style_compact = get_static_style_name(font_path, static_file_prefix)
        if not style_compact:
            continue
        cached_fonts[style_compact] = font_path
    return cached_fonts


def build_cjk_extended_static_fonts_from_cache(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
    executor: Executor | None = None,
    output_locales: set[str] | None = None,
    cache: StageCacheTracker | None = None,
) -> bool:
    base_profiles = cjk_static_base_profiles(
        font_config,
        runtime_context,
        entry,
    )
    if output_locales is not None:
        base_profiles = [
            profile
            for profile in base_profiles
            if profile.output_locale in output_locales
        ]
    profile_core_fonts = [
        (
            profile,
            get_core_static_font_styles(
                profile.base_dir,
                profile.family_name_compact,
                target_styles,
            ),
        )
        for profile in base_profiles
    ]
    profile_core_fonts = [
        (profile, core_fonts)
        for profile, core_fonts in profile_core_fonts
        if core_fonts
    ]
    if not profile_core_fonts:
        return False

    required_styles = sorted(
        {style for _, core_fonts in profile_core_fonts for style, _ in core_fonts}
    )
    resolved_base = CJKBaseResolver(
        runtime_context, font_config, executor, cache
    ).resolve_static_base(entry, required_styles)
    cached_fonts = load_cached_cjk_static_fonts(
        resolved_base.static_dir,
        resolved_base.static_file_prefix,
    )
    missing_styles = [style for style in required_styles if style not in cached_fonts]

    if missing_styles:
        raise FileNotFoundError(
            f"Resolved {entry.locale_name} static CJK base from "
            f"{resolved_base.source_kind}, but style(s) are missing: "
            f"{', '.join(missing_styles)}"
        )

    logger.debug(
        "Use cached CJK static fonts: locale=%s, source=%s, path=%s",
        entry.display_name,
        resolved_base.source_kind,
        resolved_base.static_dir,
    )

    jobs = _cached_static_merge_jobs(
        entry, runtime_context, profile_core_fonts, cached_fonts
    )

    run_process_jobs(
        font_config.pool_size,
        merge_cached_cjk_static_font_job,
        jobs,
        executor,
    )

    if entry.common_options.use_hinted:
        logger.debug("Auto-hint CJK static fonts: locale=%s", entry.display_name)
        _autohint_cached_static_profiles(
            runtime_context, font_config, profile_core_fonts, executor
        )

    return True


def _cached_static_merge_jobs(
    entry: ResolvedCJKBuildEntry,
    runtime_context: BuildRuntimeContext,
    profile_core_fonts: list[tuple[CJKStaticBaseProfile, list[tuple[str, Path]]]],
    cached_fonts: dict[str, Path],
) -> list[CJKStaticMergeJob]:
    jobs: list[CJKStaticMergeJob] = []
    for profile, core_fonts in profile_core_fonts:
        output_dir = static_output_dir(
            runtime_context.output_dir, profile.output_locale
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        jobs.extend(
            CJKStaticMergeJob(
                entry=entry,
                style_compact=style_compact,
                core_path=str(core_path),
                cjk_base_path=str(cached_fonts[style_compact]),
                output_dir=str(output_dir),
                font_config=profile.font_config,
                runtime_context=runtime_context,
                locale_suffix=profile.output_locale,
            )
            for style_compact, core_path in core_fonts
        )
    return jobs


def _autohint_cached_static_profiles(
    runtime_context: BuildRuntimeContext,
    font_config: ResolvedConfig,
    profile_core_fonts: list[tuple[CJKStaticBaseProfile, list[tuple[str, Path]]]],
    executor: Executor | None,
) -> None:
    for profile, _ in profile_core_fonts:
        autohint_static_fonts(
            static_output_dir(runtime_context.output_dir, profile.output_locale),
            font_config.ttfautohint_param,
            pool_size=font_config.pool_size,
            executor=executor,
        )


def _build_static_profiles_from_variable_instantiation(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
    executor: Executor | None,
    output_locales: set[str] | None,
    temp_root: Path,
    cache: StageCacheTracker | None,
) -> tuple[int, bool]:
    profiles = cjk_static_base_profiles(font_config, runtime_context, entry)
    if output_locales is not None:
        profiles = [
            profile for profile in profiles if profile.output_locale in output_locales
        ]
    output_count = 0
    for profile in profiles:
        locale_output_dir = temp_root / profile.output_locale.upper()
        merged_paths = build_cjk_extended_variable_fonts(
            entry,
            font_config,
            runtime_context,
            locale_output_dir,
            executor,
            output_locale=profile.output_locale,
            cache=cache,
            include_nerd_font=profile.output_locale.startswith(
                f"{font_config.get_nf_variant().directory_name}-"
            ),
        )
        instantiate_cjk_extended_static_fonts(
            entry,
            profile.font_config,
            runtime_context,
            merged_paths,
            target_styles,
            profile.output_locale,
            executor,
        )
        output_count += len(
            list(
                static_output_dir(
                    runtime_context.output_dir,
                    profile.output_locale,
                ).glob("*.ttf")
            )
        )
        shutil.rmtree(locale_output_dir, ignore_errors=True)
    return output_count, bool(profiles)


def build_cjk_extended_static_outputs(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    target_styles: list[str] | None,
    executor: Executor | None = None,
    output_locales: set[str] | None = None,
    started_at: float | None = None,
    cache: StageCacheTracker | None = None,
) -> None:
    entries = font_config.get_selected_cjk_entries()
    if not entries:
        if is_ci():
            logger.debug("Skip CJK outputs because no locale is selected")
        else:
            logger.info("Skip CJK outputs: reason=no CJK locale selected")
        return

    temp_root = Path(runtime_context.output_dir) / ".cjk-temp"
    built_any = False
    try:
        for entry in entries:
            task_started_at = (
                started_at
                if started_at is not None
                else log_task(
                    TaskName.CJK,
                    "Build CJK static outputs (%s)",
                    entry.display_name,
                    task_label=entry.locale_name.lower(),
                )
            )
            started_at = None
            built_from_cache = build_cjk_extended_static_fonts_from_cache(
                entry,
                font_config,
                runtime_context,
                target_styles,
                executor,
                output_locales,
                cache,
            )
            if built_from_cache:
                built_any = True
                output_locales_for_count = output_locales or {
                    entry.locale_name,
                    font_config.get_nf_variant().cjk_directory_name(entry.locale_name),
                }
                output_count = sum(
                    len(
                        list(
                            static_output_dir(
                                runtime_context.output_dir,
                                locale,
                            ).glob("*.ttf")
                        )
                    )
                    for locale in output_locales_for_count
                )
                log_task_complete(task_started_at, f"{output_count} fonts")
                continue

            output_count, built_profile = (
                _build_static_profiles_from_variable_instantiation(
                    entry,
                    font_config,
                    runtime_context,
                    target_styles,
                    executor,
                    output_locales,
                    temp_root,
                    cache,
                )
            )
            built_any = built_any or built_profile
            log_task_complete(task_started_at, f"{output_count} fonts")
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

    runtime_context.is_cjk_built = built_any
    if not built_any:
        logger.warning(
            "Skip CJK outputs: locales=%s, mode=%s, reason=all selected locale builds failed",
            ",".join(entry.locale_name for entry in entries),
            font_config.cjk_output_format,
        )
