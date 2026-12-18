from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from scripts.cjk.builder import build_cjk_fonts
from scripts.cjk.resolver import CJKBaseResolver
from scripts.cjk.static import (
    apply_cjk_meta_table,
    build_cjk_family_name,
    build_cjk_postscript_prefix,
    resolve_cjk_meta_params,
)
from scripts.cjk.variable import (
    drop_font_tables,
    merge_masters_into_vf,
    merge_vf,
    recalculate_font_metrics,
)
from scripts.font_ops.fonttools import load_font, save_font_atomic
from scripts.font_ops.names import update_font_names
from scripts.font_ops.opentype import add_weight_axis_values_to_stat
from scripts.font_ops.transform import reduce_glyph_side_bearings
from scripts.pipeline.artifacts import merged_variable_name, variable_output_dir
from scripts.pipeline.nerd_fonts import load_nerd_font_variable_source
from scripts.utils.logging import TaskName, log_task, log_task_complete, logger
from scripts.utils.process import is_ci

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.config.runtime import BuildRuntimeContext
    from scripts.pipeline.cache import StageCacheTracker


def ensure_cjk_variable_fonts(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    github_mirror: str,
    executor: Executor | None = None,
    runtime_context: BuildRuntimeContext | None = None,
    cache: StageCacheTracker | None = None,
) -> tuple[Path, Path]:
    preset_config = entry.build_config
    regular_path = preset_config.output.dir / preset_config.output.regular_variable
    italic_path = preset_config.output.dir / preset_config.output.italic_variable

    if (
        cache.cjk_base(entry)
        if cache
        else (
            not entry.common_options.clean_cache
            and regular_path.is_file()
            and italic_path.is_file()
        )
    ):
        logger.info("Reuse cached CJK variable fonts: %s", entry.display_name)
        logger.debug(
            "Cached CJK variable paths: regular=%s, italic=%s",
            regular_path,
            italic_path,
        )
        return regular_path, italic_path

    if (
        not entry.common_options.clean_cache
        and runtime_context is not None
        and CJKBaseResolver(
            runtime_context, font_config, executor
        ).ensure_variable_base(entry)
        and regular_path.is_file()
        and italic_path.is_file()
    ):
        logger.info("Reuse downloaded CJK variable fonts: %s", entry.display_name)
        if cache:
            cache.cjk_base(entry, rebuilt=True)
        return regular_path, italic_path

    logger.info("Build CJK variable fonts: %s", entry.display_name)
    build_cjk_fonts(
        preset_config,
        font_config,
        vf_only=True,
        executor=executor,
        github_mirror=github_mirror,
    )
    if cache:
        cache.cjk_base(entry, rebuilt=True)

    return regular_path, italic_path


def build_cjk_extended_variable_fonts(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    output_dir: Path,
    executor: Executor | None = None,
    output_locale: str | None = None,
    include_nerd_font: bool = False,
    cache: StageCacheTracker | None = None,
) -> tuple[Path, Path]:
    base_variable_paths = ensure_cjk_variable_fonts(
        entry,
        font_config,
        runtime_context.effective_github_mirror,
        executor,
        runtime_context,
        cache,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    core_pairs = (
        (
            False,
            Path(runtime_context.output_variable)
            / f"{font_config.family_name_compact}[wght].ttf",
        ),
        (
            True,
            Path(runtime_context.output_variable)
            / f"{font_config.family_name_compact}-Italic[wght].ttf",
        ),
    )
    base_pairs = (
        (False, base_variable_paths[0]),
        (True, base_variable_paths[1]),
    )
    output_paths: list[Path] = []
    nerd_font = (
        load_nerd_font_variable_source(font_config, runtime_context)
        if include_nerd_font
        else None
    )

    try:
        for (is_italic, base_path), (_, extra_path) in zip(
            core_pairs, base_pairs, strict=False
        ):
            output_paths.append(
                _merge_cjk_variable_font(
                    entry,
                    font_config,
                    base_path,
                    extra_path,
                    output_dir,
                    is_italic,
                    output_locale or entry.locale_name,
                    nerd_font,
                )
            )
    finally:
        if nerd_font is not None:
            nerd_font.close()

    return output_paths[0], output_paths[1]


def _merge_cjk_variable_font(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    base_path: Path,
    extra_path: Path,
    output_dir: Path,
    is_italic: bool,
    locale_suffix: str,
    nerd_font,
) -> Path:
    if not base_path.exists():
        raise FileNotFoundError(f"Core variable font not found: {base_path}")
    if not extra_path.exists():
        raise FileNotFoundError(f"CJK variable font not found: {extra_path}")
    merged_font = load_font(base_path, decompile=True)
    try:
        nf_added_glyphs, nf_added_codepoints = _merge_nerd_font(merged_font, nerd_font)
        merged_font, cjk_added_glyphs, cjk_added_codepoints = merge_vf(
            merged_font, extra_path
        )
        _postprocess_cjk_variable_font(merged_font, font_config, cjk_added_glyphs)
        postscript_prefix = _update_cjk_variable_names(
            merged_font, entry, font_config, locale_suffix, is_italic
        )
        output_path = output_dir / merged_variable_name(postscript_prefix, is_italic)
        logger.debug(
            "Merge CJK variable font: locale=%s, nf_glyphs_added=%s, "
            "nf_unicodes_added=%s, cjk_glyphs_added=%s, cjk_unicodes_added=%s",
            entry.display_name,
            nf_added_glyphs,
            nf_added_codepoints,
            len(cjk_added_glyphs),
            cjk_added_codepoints,
        )
        save_font_atomic(merged_font, output_path)
        logger.info("Saved merged variable font to %s", output_path)
        return output_path
    finally:
        merged_font.close()


def _merge_nerd_font(merged_font, nerd_font) -> tuple[int, int]:
    if nerd_font is None:
        return 0, 0
    added, added_codepoints = merge_masters_into_vf(
        merged_font, nerd_font, nerd_font, nerd_font
    )
    return len(added), added_codepoints


def _postprocess_cjk_variable_font(
    merged_font, font_config: ResolvedConfig, cjk_added_glyphs: list[str]
) -> None:
    if font_config.get_width_name():
        reduce_glyph_side_bearings(
            merged_font,
            cjk_added_glyphs,
            {
                font_config.glyph_width: font_config.get_target_width(),
                2 * font_config.glyph_width: 2 * font_config.get_target_width(),
            },
        )
    recalculate_font_metrics(merged_font)
    merged_font.table("OS/2").xAvgCharWidth = font_config.get_target_width()
    drop_font_tables(merged_font, ("HVAR", "VVAR"))


def _update_cjk_variable_names(
    merged_font,
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    locale_suffix: str,
    is_italic: bool,
) -> str:
    nf_variant = font_config.get_nf_variant()
    nf_prefix = f"{nf_variant.directory_name}-"
    if locale_suffix.startswith(nf_prefix):
        locale_name = locale_suffix.removeprefix(nf_prefix)
        family_name = f"{font_config.family_name} {nf_variant.symbol} {locale_name}"
        postscript_prefix = (
            f"{font_config.family_name_compact}-{nf_variant.symbol}-{locale_name}"
        )
    else:
        family_name = build_cjk_family_name(font_config, locale_suffix)
        postscript_prefix = build_cjk_postscript_prefix(font_config, locale_suffix)
    style_name = "Italic" if is_italic else "Regular"
    update_font_names(
        font=merged_font,
        font_config=font_config,
        family_name=family_name,
        style_name=style_name,
        full_name=f"{family_name} {style_name}",
        postscript_name=postscript_prefix + ("-Italic" if is_italic else ""),
        is_skip_subfamily=True,
        narrow=entry.common_options.narrow,
        variable=True,
    )
    add_weight_axis_values_to_stat(merged_font, italic=is_italic)
    apply_cjk_meta_table(merged_font, *resolve_cjk_meta_params(entry))
    return postscript_prefix


def _build_variable_profiles_for_entry(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
    executor: Executor | None,
    output_locales: set[str] | None,
    cache: StageCacheTracker | None,
) -> list[Path]:
    include_nf = font_config.nerd_font.enable and entry.common_options.with_nerd_font
    profiles: list[tuple[str, bool]] = []
    if include_nf:
        profiles.append(
            (
                font_config.get_nf_variant().cjk_directory_name(entry.locale_name),
                True,
            )
        )
    if not include_nf or font_config.use_cjk_both:
        profiles.append((entry.locale_name, False))
    if output_locales is not None:
        profiles = [profile for profile in profiles if profile[0] in output_locales]

    output_paths: list[Path] = []
    for output_locale, profile_include_nf in profiles:
        output_paths.extend(
            build_cjk_extended_variable_fonts(
                entry,
                font_config,
                runtime_context,
                variable_output_dir(runtime_context.output_dir, output_locale),
                executor,
                output_locale=output_locale,
                include_nerd_font=profile_include_nf,
                cache=cache,
            )
        )
    return output_paths


def build_cjk_extended_variable_outputs(
    font_config: ResolvedConfig,
    runtime_context: BuildRuntimeContext,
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

    for entry in entries:
        task_started_at = (
            started_at
            if started_at is not None
            else log_task(
                TaskName.CJK,
                "Build CJK variable outputs (%s)",
                entry.display_name,
                task_label=entry.locale_name.lower(),
            )
        )
        started_at = None
        output_paths = _build_variable_profiles_for_entry(
            entry, font_config, runtime_context, executor, output_locales, cache
        )
        log_task_complete(task_started_at, f"{len(output_paths)} fonts")

    runtime_context.is_cjk_built = True
