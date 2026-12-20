from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

from fontTools.feaLib import ast as fea_ast
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.feaLib.parser import Parser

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
from scripts.feature.compiler import CJK_FEATURES, generate_fea_string_cn_only
from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    update_font_names,
)
from scripts.font_ops.opentype import (
    add_weight_axis_values_to_stat,
    normalize_googlefonts_stat,
)
from scripts.font_ops.transform import reduce_glyph_side_bearings
from scripts.pipeline.artifacts import merged_variable_name, variable_output_dir
from scripts.pipeline.nerd_fonts import load_nerd_font_variable_source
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


@dataclass(frozen=True)
class CJKVariableMergeJob:
    entry: ResolvedCJKBuildEntry
    font_config: ResolvedConfig
    runtime_context: BuildRuntimeContext
    base_path: str
    extra_path: str
    output_dir: str
    is_italic: bool
    locale_suffix: str
    include_nerd_font: bool


class _GSUBOTTables(Protocol):
    def LookupList(self) -> Any: ...
    def FeatureList(self) -> Any: ...
    def ScriptList(self) -> Any: ...
    def DefaultLangSys(self) -> Any: ...


def _merge_gsub_table(target_font: TTFont, source_font: TTFont) -> None:
    """Append CJK-only GSUB lookups, features, and language links into target_font."""
    if "GSUB" not in source_font:
        return
    src_gsub = source_font["GSUB"].table
    if src_gsub.LookupList is None or src_gsub.FeatureList is None:
        return
    if "GSUB" not in target_font:
        target_font["GSUB"] = deepcopy(source_font["GSUB"])
        return

    from fontTools.ttLib.tables import otTables as ot

    ot_tables = cast("_GSUBOTTables", ot)
    dst_gsub = target_font["GSUB"].table
    if dst_gsub.LookupList is None:
        lookup_list = ot_tables.LookupList()
        lookup_list.Lookup = []
        dst_gsub.LookupList = lookup_list
    if dst_gsub.FeatureList is None:
        feature_list = ot_tables.FeatureList()
        feature_list.FeatureRecord = []
        dst_gsub.FeatureList = feature_list
    if dst_gsub.ScriptList is None:
        script_list = ot_tables.ScriptList()
        script_list.ScriptRecord = []
        dst_gsub.ScriptList = script_list

    dst_lookups: Any = dst_gsub.LookupList
    lookup_offset = len(dst_lookups.Lookup)
    dst_lookups.Lookup.extend(deepcopy(src_gsub.LookupList.Lookup))
    dst_lookups.LookupCount = len(dst_lookups.Lookup)

    feature_index_map: dict[int, int] = {}
    for src_index, src_record in enumerate(src_gsub.FeatureList.FeatureRecord):
        new_record = deepcopy(src_record)
        new_record.Feature.LookupListIndex = [
            idx + lookup_offset for idx in new_record.Feature.LookupListIndex
        ]
        new_record.Feature.LookupCount = len(new_record.Feature.LookupListIndex)
        existing_index = next(
            (
                i
                for i, rec in enumerate(dst_gsub.FeatureList.FeatureRecord)
                if rec.FeatureTag == new_record.FeatureTag
            ),
            None,
        )
        if existing_index is not None and new_record.FeatureTag in {"locl", "ccmp"}:
            dst_feat = dst_gsub.FeatureList.FeatureRecord[existing_index].Feature
            dst_feat.LookupListIndex.extend(new_record.Feature.LookupListIndex)
            dst_feat.LookupCount = len(dst_feat.LookupListIndex)
            feature_index_map[src_index] = existing_index
        else:
            feature_index_map[src_index] = len(dst_gsub.FeatureList.FeatureRecord)
            dst_gsub.FeatureList.FeatureRecord.append(new_record)
    dst_gsub.FeatureList.FeatureCount = len(dst_gsub.FeatureList.FeatureRecord)

    def _merge_lang_sys(dst_lang_sys, src_lang_sys) -> None:
        for src_feat_idx in src_lang_sys.FeatureIndex:
            mapped = feature_index_map[src_feat_idx]
            if mapped not in dst_lang_sys.FeatureIndex:
                dst_lang_sys.FeatureIndex.append(mapped)
        dst_lang_sys.FeatureCount = len(dst_lang_sys.FeatureIndex)

    if src_gsub.ScriptList is None:
        return
    for src_script_rec in src_gsub.ScriptList.ScriptRecord:
        dst_script_rec = next(
            (
                rec
                for rec in dst_gsub.ScriptList.ScriptRecord
                if rec.ScriptTag == src_script_rec.ScriptTag
            ),
            None,
        )
        if dst_script_rec is None:
            new_script = deepcopy(src_script_rec)
            if new_script.Script.DefaultLangSys is not None:
                new_script.Script.DefaultLangSys.FeatureIndex = [
                    feature_index_map[i]
                    for i in new_script.Script.DefaultLangSys.FeatureIndex
                ]
                new_script.Script.DefaultLangSys.FeatureCount = len(
                    new_script.Script.DefaultLangSys.FeatureIndex
                )
            for lang_rec in new_script.Script.LangSysRecord:
                lang_rec.LangSys.FeatureIndex = [
                    feature_index_map[i] for i in lang_rec.LangSys.FeatureIndex
                ]
                lang_rec.LangSys.FeatureCount = len(lang_rec.LangSys.FeatureIndex)
            dst_gsub.ScriptList.ScriptRecord.append(new_script)
            continue

        dst_script = dst_script_rec.Script
        src_script = src_script_rec.Script
        if src_script.DefaultLangSys is not None:
            if dst_script.DefaultLangSys is None:
                default_lang_sys = ot_tables.DefaultLangSys()
                default_lang_sys.ReqFeatureIndex = 0xFFFF
                default_lang_sys.FeatureIndex = []
                dst_script.DefaultLangSys = default_lang_sys
            _merge_lang_sys(dst_script.DefaultLangSys, src_script.DefaultLangSys)

        for src_lang_rec in src_script.LangSysRecord:
            dst_lang_rec = next(
                (
                    rec
                    for rec in dst_script.LangSysRecord
                    if rec.LangSysTag == src_lang_rec.LangSysTag
                ),
                None,
            )
            if dst_lang_rec is None:
                new_lang_rec = deepcopy(src_lang_rec)
                new_lang_rec.LangSys.FeatureIndex = [
                    feature_index_map[i] for i in new_lang_rec.LangSys.FeatureIndex
                ]
                new_lang_rec.LangSys.FeatureCount = len(
                    new_lang_rec.LangSys.FeatureIndex
                )
                dst_script.LangSysRecord.append(new_lang_rec)
            else:
                _merge_lang_sys(dst_lang_rec.LangSys, src_lang_rec.LangSys)
        dst_script.LangSysCount = len(dst_script.LangSysRecord)
    dst_gsub.ScriptList.ScriptCount = len(dst_gsub.ScriptList.ScriptRecord)


def _filter_cn_fea_for_glyphs(fea_source: str, glyph_set: set[str]) -> str:
    """Keep only CN-only substitution statements whose glyphs exist in the font."""
    parsed = Parser(StringIO(fea_source), glyphNames=tuple(sorted(glyph_set))).parse()

    def filter_statements(statements: list[Any]) -> list[Any]:
        kept: list[Any] = []
        for stmt in statements:
            if isinstance(stmt, fea_ast.SingleSubstStatement):
                if all(g in glyph_set for g in (*stmt.glyphs, *stmt.replacements)):
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.LigatureSubstStatement):
                if stmt.replacement in glyph_set and all(
                    g in glyph_set for group in stmt.glyphs for g in group
                ):
                    kept.append(stmt)
            elif isinstance(stmt, (fea_ast.LookupBlock, fea_ast.FeatureBlock)):
                stmt.statements = filter_statements(stmt.statements)
                has_rules = any(
                    not isinstance(
                        s,
                        (
                            fea_ast.Comment,
                            fea_ast.LanguageStatement,
                            fea_ast.NestedBlock,
                        ),
                    )
                    for s in stmt.statements
                )
                if has_rules:
                    kept.append(stmt)
            else:
                kept.append(stmt)
        return kept

    parsed.statements = filter_statements(parsed.statements)
    # Remove lookup references pointing to filtered-out lookups.
    defined_lookups = {
        s.name for s in parsed.statements if isinstance(s, fea_ast.LookupBlock)
    }

    def prune_refs(statements: list[Any]) -> list[Any]:
        kept: list[Any] = []
        for stmt in statements:
            if isinstance(stmt, fea_ast.LookupReferenceStatement):
                if stmt.lookup.name in defined_lookups:
                    kept.append(stmt)
            elif isinstance(stmt, (fea_ast.LookupBlock, fea_ast.FeatureBlock)):
                stmt.statements = prune_refs(stmt.statements)
                kept.append(stmt)
            else:
                kept.append(stmt)
        return kept

    parsed.statements = prune_refs(parsed.statements)
    return parsed.asFea()


def _freeze_variable_cjk_features(
    merged_font: TTFont,
    cn_gsub_font: TTFont,
    tags: set[str],
) -> None:
    """Freeze single substitutions from CN-only GSUB while copying gvar deltas."""
    if not tags or "GSUB" not in cn_gsub_font:
        return
    gsub = cn_gsub_font["GSUB"].table
    if gsub.FeatureList is None or gsub.LookupList is None:
        return
    glyf = merged_font["glyf"].glyphs
    hmtx = merged_font["hmtx"].metrics
    gvar = merged_font["gvar"].variations if "gvar" in merged_font else None
    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag not in tags:
            continue
        for lookup_index in record.Feature.LookupListIndex:
            lookup = gsub.LookupList.Lookup[lookup_index]
            if lookup.LookupType != 1:
                continue
            for subtable in lookup.SubTable:
                mapping = getattr(subtable, "mapping", None)
                if mapping is None:
                    ext = getattr(subtable, "ExtSubTable", None)
                    mapping = getattr(ext, "mapping", None)
                if not mapping:
                    continue
                for source, target in mapping.items():
                    if source not in glyf or target not in glyf:
                        continue
                    glyf[source] = deepcopy(glyf[target])
                    if target in hmtx:
                        hmtx[source] = hmtx[target]
                    if gvar is not None:
                        gvar[source] = deepcopy(gvar.get(target, []))


def _apply_cjk_variable_features(
    merged_font: TTFont,
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
) -> None:
    """Compile and merge CN-only OpenType features and apply preset freeze_feature."""
    glyph_order = merged_font.getGlyphOrder()
    glyph_set = set(glyph_order)
    fea_source = _filter_cn_fea_for_glyphs(generate_fea_string_cn_only(), glyph_set)
    if not fea_source.strip():
        return
    cn_feat_font = TTFont(recalcTimestamp=False)
    try:
        cn_feat_font.setGlyphOrder(list(glyph_order))
        addOpenTypeFeaturesFromString(cn_feat_font, fea_source)
        if "GSUB" not in cn_feat_font:
            return
        _merge_gsub_table(merged_font, cn_feat_font)
        cjk_tags = {feature.tag for feature in CJK_FEATURES}
        freeze_tags = {
            tag
            for tag in cjk_tags
            if font_config.feature_freeze.get(tag, "").upper().startswith("ENABLE")
        }
        if (
            entry.build_config.freeze_feature is not None
            and entry.build_config.freeze_feature in cjk_tags
        ):
            freeze_tags.add(entry.build_config.freeze_feature)
        if freeze_tags:
            _freeze_variable_cjk_features(merged_font, cn_feat_font, freeze_tags)
    finally:
        cn_feat_font.close()


def ensure_cjk_variable_fonts(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    github_mirror: str,
    executor: Executor | None = None,
    runtime_context: BuildRuntimeContext | None = None,
    cache: StageCacheTracker | None = None,
) -> tuple[Path, Path]:
    return CJKBaseResolver(
        runtime_context, font_config, executor, cache, github_mirror=github_mirror
    ).resolve_variable_base(entry)


def _merge_cjk_variable_font_job(job: CJKVariableMergeJob) -> Path:
    set_log_task(job.entry.locale_name.lower())
    nerd_font = (
        load_nerd_font_variable_source(job.font_config, job.runtime_context)
        if job.include_nerd_font
        else None
    )
    try:
        return _merge_cjk_variable_font(
            job.entry,
            job.font_config,
            Path(job.base_path),
            Path(job.extra_path),
            Path(job.output_dir),
            job.is_italic,
            job.locale_suffix,
            nerd_font,
        )
    finally:
        if nerd_font is not None:
            nerd_font.close()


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
    nf_symbol = font_config.get_nf_variant().symbol
    nf_var_dir = Path(runtime_context.output_nf_variable)
    nf_var_pairs = (
        (
            False,
            nf_var_dir / f"{font_config.family_name_compact}-{nf_symbol}[wght].ttf",
        ),
        (
            True,
            nf_var_dir
            / f"{font_config.family_name_compact}-{nf_symbol}-Italic[wght].ttf",
        ),
    )
    reuse_nf_variable = (
        include_nerd_font
        and font_config.nerd_font.variable
        and all(p.is_file() for _, p in nf_var_pairs)
    )
    core_pairs = (
        nf_var_pairs
        if reuse_nf_variable
        else (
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
    )
    base_pairs = (
        (False, base_variable_paths[0]),
        (True, base_variable_paths[1]),
    )
    need_nf_merge = include_nerd_font and not reuse_nf_variable
    jobs = [
        CJKVariableMergeJob(
            entry=entry,
            font_config=font_config,
            runtime_context=runtime_context,
            base_path=str(base_path),
            extra_path=str(extra_path),
            output_dir=str(output_dir),
            is_italic=is_italic,
            locale_suffix=output_locale or entry.locale_name,
            include_nerd_font=need_nf_merge,
        )
        for (is_italic, base_path), (_, extra_path) in zip(
            core_pairs, base_pairs, strict=False
        )
    ]
    output_paths = run_process_jobs(
        font_config.pool_size,
        _merge_cjk_variable_font_job,
        jobs,
        executor,
    )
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
        with load_font(extra_path, decompile=True) as extra:
            # Older preset italic bases discarded the feature font's axis map
            # when rebuilding the min/default/max masters. Restore only that
            # known mapping, then validate it against the Latin axes as usual.
            if (
                is_italic
                and entry.download_locale
                and "avar" not in extra
                and "avar" in merged_font
            ):
                with load_font(entry.build_config.feature_font_path) as feature:
                    if "avar" in feature:
                        extra["avar"] = deepcopy(feature["avar"])
            merged_font, cjk_added_glyphs, cjk_added_codepoints = merge_vf(
                merged_font, extra
            )
        _apply_cjk_variable_features(merged_font, entry, font_config)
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
    if font_config.get_nf_suffix() == "Propo":
        if "post" in merged_font:
            merged_font.table("post").isFixedPitch = False
        if "OS/2" in merged_font:
            panose = merged_font.table("OS/2").panose
            panose.bProportion = 0
            panose.bSpacing = 0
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
        narrow=False,
        variable=True,
    )
    add_weight_axis_values_to_stat(merged_font, italic=is_italic)
    normalize_googlefonts_stat(merged_font, italic=is_italic)
    normalize_googlefonts_variable_names(merged_font, italic=is_italic)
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
