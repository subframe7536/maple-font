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
from scripts.feature.apply import apply_binary_features
from scripts.feature.compiler import CJK_FEATURES, generate_fea_string_cn_only
from scripts.font_ops.fonttools import TTFont, load_font, save_font_atomic
from scripts.font_ops.names import (
    normalize_googlefonts_variable_names,
    update_font_names,
)
from scripts.font_ops.transform import reduce_glyph_side_bearings
from scripts.font_ops.variable import (
    drop_font_tables,
    merge_masters_into_vf,
    merge_vf,
    recalculate_font_metrics,
)
from scripts.pipeline.cjk.postprocess import (
    apply_cjk_meta_table,
    build_cjk_family_name,
    build_cjk_postscript_prefix,
    resolve_cjk_meta_params,
)
from scripts.pipeline.nerd_font.source import load_nerd_font_variable_source
from scripts.pipeline.outputs import OUT, feature_file, glyph_aliases, variable_files
from scripts.utils.logging import (
    logger,
    set_log_task,
)
from scripts.utils.process import run_process_jobs

if TYPE_CHECKING:
    from concurrent.futures import Executor

    from scripts.config.base import ResolvedCJKBuildEntry, ResolvedConfig
    from scripts.pipeline.cjk import CJKOutput
    from scripts.pipeline.outputs import Layout


@dataclass(frozen=True)
class CJKVariableMergeJob:
    entry: ResolvedCJKBuildEntry
    font_config: ResolvedConfig
    layout: Layout
    base_path: str
    extra_path: str
    output_dir: str
    is_italic: bool
    locale_suffix: str
    merge_nerd_font: bool
    is_proportional: bool


class _GSUBOTTables(Protocol):
    def LookupList(self) -> Any: ...
    def FeatureList(self) -> Any: ...
    def ScriptList(self) -> Any: ...
    def LangSysRecord(self) -> Any: ...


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

    # CN-only rules contain direct substitutions. Keep each language's locl
    # independent and extend the default feature set for Chinese languages.
    records = dst_gsub.FeatureList.FeatureRecord
    composition = {i for i, r in enumerate(records) if r.FeatureTag == "ccmp"}
    composition_fallback = []
    additions = []
    localized = []
    for src_record in src_gsub.FeatureList.FeatureRecord:
        record = deepcopy(src_record)
        record.Feature.LookupListIndex = [
            i + lookup_offset for i in record.Feature.LookupListIndex
        ]
        if record.FeatureTag == "ccmp" and composition:
            # Preserve distinct language-specific composition rules.
            for index in composition:
                feature = records[index].Feature
                feature.LookupListIndex.extend(record.Feature.LookupListIndex)
                feature.LookupCount = len(feature.LookupListIndex)
            composition_fallback.append(len(records))
            records.append(record)
            continue
        (localized if record.FeatureTag == "locl" else additions).append(len(records))
        records.append(record)

    scripts = dst_gsub.ScriptList.ScriptRecord
    default = next((s for s in scripts if s.ScriptTag == "DFLT"), None)
    if default and localized:
        for tag in ("hani", "kana", "hang"):
            if not any(s.ScriptTag == tag for s in scripts):
                clone = deepcopy(default)
                clone.ScriptTag = tag
                scripts.append(clone)
    scripts.sort(key=lambda s: s.ScriptTag)
    dst_gsub.ScriptList.ScriptCount = len(scripts)
    order = sorted(range(len(records)), key=lambda i: records[i].FeatureTag)
    indices = {old: new for new, old in enumerate(order)}
    dst_gsub.FeatureList.FeatureRecord = [records[i] for i in order]
    dst_gsub.FeatureList.FeatureCount = len(order)

    for script_record in scripts:
        script = script_record.Script
        languages = script.LangSysRecord
        if (
            localized
            and script_record.ScriptTag in {"DFLT", "hani", "latn"}
            and script.DefaultLangSys
        ):
            for tag in ("ZHH ", "ZHT "):
                if not any(lang.LangSysTag == tag for lang in languages):
                    lang = ot_tables.LangSysRecord()
                    lang.LangSysTag = tag
                    lang.LangSys = deepcopy(script.DefaultLangSys)
                    languages.append(lang)
        languages.sort(key=lambda lang: lang.LangSysTag)
        script.LangSysCount = len(languages)
        systems = [(lang.LangSysTag, lang.LangSys) for lang in languages]
        if script.DefaultLangSys:
            systems.append(("dflt", script.DefaultLangSys))
        for tag, system in systems:
            selected = [*system.FeatureIndex, *additions]
            if composition.isdisjoint(system.FeatureIndex):
                selected.extend(composition_fallback)
            if tag.strip() in {"ZHH", "ZHT"}:
                selected.extend(localized)
            system.FeatureIndex = sorted({indices[i] for i in selected})
            system.FeatureCount = len(system.FeatureIndex)
            if system.ReqFeatureIndex != 0xFFFF:
                system.ReqFeatureIndex = indices[system.ReqFeatureIndex]
    variations = getattr(dst_gsub, "FeatureVariations", None)
    if variations:
        for variation in variations.FeatureVariationRecord:
            if variation.FeatureTableSubstitution:
                for sub in variation.FeatureTableSubstitution.SubstitutionRecord:
                    sub.FeatureIndex = indices[sub.FeatureIndex]


def _filter_cn_fea_for_glyphs(
    fea_source: str,
    glyph_set: set[str],
    *,
    disabled_tags: set[str] | None = None,
) -> str:
    """Keep only CN-only substitution statements whose glyphs exist in the font."""
    parsed = Parser(StringIO(fea_source)).parse()
    disabled = disabled_tags or set()

    def filter_statements(statements: list[Any]) -> list[Any]:
        kept: list[Any] = []
        for stmt in statements:
            if isinstance(stmt, fea_ast.SingleSubstStatement):
                if all(
                    g in glyph_set
                    for expr in (*stmt.glyphs, *stmt.replacements)
                    for g in expr.glyphSet()
                ):
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.LigatureSubstStatement):
                if stmt.replacement in glyph_set and all(
                    g in glyph_set for group in stmt.glyphs for g in group.glyphSet()
                ):
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.GlyphClassDefinition):
                stmt.glyphs.glyphs = [
                    g
                    for g in stmt.glyphs.glyphs
                    if not isinstance(g, str) or g in glyph_set
                ]
                if stmt.glyphs.glyphs:
                    kept.append(stmt)
            elif isinstance(stmt, fea_ast.FeatureBlock) and stmt.name in disabled:
                # Drop the disabled feature block while preserving any nested
                # lookup/class definitions that other features may reference.
                hoisted = [
                    child
                    for child in stmt.statements
                    if isinstance(
                        child, (fea_ast.GlyphClassDefinition, fea_ast.LookupBlock)
                    )
                ]
                kept.extend(filter_statements(hoisted))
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
    defined_lookups: set[str] = set()

    def collect_lookups(statements: list[Any]) -> None:
        for s in statements:
            if isinstance(s, fea_ast.LookupBlock):
                defined_lookups.add(s.name)
                collect_lookups(s.statements)
            elif isinstance(s, fea_ast.FeatureBlock):
                collect_lookups(s.statements)

    collect_lookups(parsed.statements)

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

    parsed.statements = [
        stmt
        for stmt in prune_refs(parsed.statements)
        if not isinstance(stmt, fea_ast.FeatureBlock)
        or any(
            isinstance(
                rule,
                (
                    fea_ast.SingleSubstStatement,
                    fea_ast.LigatureSubstStatement,
                    fea_ast.LookupBlock,
                    fea_ast.LookupReferenceStatement,
                ),
            )
            for rule in stmt.statements
        )
    ]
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
            if lookup.LookupType not in (1, 7):
                continue
            for subtable in lookup.SubTable:
                if lookup.LookupType == 7:
                    if getattr(subtable, "ExtensionLookupType", None) != 1:
                        continue
                    subtable = getattr(subtable, "ExtSubTable", None)
                    if subtable is None:
                        continue
                mapping = getattr(subtable, "mapping", None)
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
    *,
    is_italic: bool,
) -> None:
    """Apply the selected CJK feature source and bake frozen outlines."""
    cjk_tags = frozenset(feature.tag for feature in CJK_FEATURES)
    preset_freeze = entry.build_config.freeze_feature
    if font_config.apply_fea_file:
        outline_tags = set(cjk_tags)
        if preset_freeze is not None:
            font_config = deepcopy(font_config)
            font_config.feature_freeze[preset_freeze] = "enable"
            outline_tags.add(preset_freeze)
        # The style-specific CJK file includes the Latin rules too, so compile
        # it in place instead of appending a second copy of those lookups.
        apply_binary_features(
            config=font_config,
            font=merged_font,
            issue_fea_dir=OUT,
            is_italic=is_italic,
            is_cn=True,
            fea_path=str(feature_file(is_italic, True)),
            outline_tags=frozenset(outline_tags),
            glyph_aliases=glyph_aliases(is_italic),
        )
        return

    glyph_order = merged_font.getGlyphOrder()
    glyph_set = set(glyph_order)
    freeze_tags = {
        tag
        for tag in cjk_tags
        if font_config.feature_freeze.get(tag, "").upper().startswith("ENABLE")
    }
    disabled_tags = {
        tag
        for tag in cjk_tags
        if font_config.feature_freeze.get(tag, "").upper().startswith("DISABLE")
    }
    if preset_freeze is not None and preset_freeze in cjk_tags:
        freeze_tags.add(preset_freeze)
        disabled_tags.discard(preset_freeze)
    fea_source = _filter_cn_fea_for_glyphs(
        generate_fea_string_cn_only(),
        glyph_set,
        disabled_tags=disabled_tags,
    )
    if fea_source.strip():
        cn_feat_font = TTFont(recalcTimestamp=False)
        try:
            cn_feat_font.setGlyphOrder(list(glyph_order))
            if "name" in merged_font:
                cn_feat_font["name"] = deepcopy(merged_font["name"])
            addOpenTypeFeaturesFromString(cn_feat_font, fea_source)
            if "GSUB" in cn_feat_font:
                _merge_gsub_table(merged_font, cn_feat_font)
                if "name" in cn_feat_font:
                    merged_font["name"] = cn_feat_font["name"]
                if freeze_tags:
                    _freeze_variable_cjk_features(
                        merged_font, cn_feat_font, freeze_tags
                    )
        finally:
            cn_feat_font.close()

    if preset_freeze is not None and preset_freeze not in cjk_tags:
        _freeze_variable_cjk_features(merged_font, merged_font, {preset_freeze})


def _merge_cjk_variable_font_job(job: CJKVariableMergeJob) -> Path:
    set_log_task(job.entry.locale_name.lower())
    nerd_font = (
        load_nerd_font_variable_source(job.font_config, job.layout)
        if job.merge_nerd_font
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
            is_proportional=job.is_proportional,
        )
    finally:
        if nerd_font is not None:
            nerd_font.close()


def _profile_jobs(
    cfg: ResolvedConfig,
    layout: Layout,
    out: CJKOutput,
    base_variable_paths: tuple[Path, Path],
) -> list[CJKVariableMergeJob]:
    """Regular and italic merge jobs for one output profile."""
    layout[out.name].mkdir(parents=True, exist_ok=True)
    nf_variant = cfg.get_nf_variant()
    # With variable Nerd Font the Nerd Font glyphs are already in the core fonts.
    reuse_nf_variable = out.nf and cfg.nerd_font.variable
    core_dir = layout["nf-variable"] if reuse_nf_variable else layout["variable"]
    prefix = cfg.family_name_compact
    if reuse_nf_variable:
        prefix += f"-{nf_variant.symbol}"
    core_paths = variable_files(core_dir, prefix)
    return [
        CJKVariableMergeJob(
            entry=out.entry,
            font_config=cfg,
            layout=layout,
            base_path=str(core_path),
            extra_path=str(cjk_path),
            output_dir=str(layout[out.name]),
            is_italic=is_italic,
            locale_suffix=out.locale,
            merge_nerd_font=out.nf and not reuse_nf_variable,
            is_proportional=out.nf and nf_variant.suffix == "Propo",
        )
        for is_italic, core_path, cjk_path in zip(
            (False, True), core_paths, base_variable_paths, strict=True
        )
    ]


def _merge_cjk_variable_font(
    entry: ResolvedCJKBuildEntry,
    font_config: ResolvedConfig,
    base_path: Path,
    extra_path: Path,
    output_dir: Path,
    is_italic: bool,
    locale_suffix: str,
    nerd_font,
    *,
    is_proportional: bool,
) -> Path:
    if not base_path.exists():
        raise FileNotFoundError(f"Core variable font not found: {base_path}")
    if not extra_path.exists():
        raise FileNotFoundError(f"CJK variable font not found: {extra_path}")
    merged_font = load_font(base_path, decompile=True)
    try:
        nf_added_glyphs, nf_added_codepoints = _merge_nerd_font(merged_font, nerd_font)
        with load_font(extra_path, decompile=True) as extra:
            # Maple CJK masters occupy normalized min/default/max positions.
            # Map them to the corresponding Latin master positions, including
            # custom Regular coordinates, without relaxing generic VF checks.
            latin_axis = merged_font["fvar"].axes
            cjk_axis = extra["fvar"].axes
            if (
                len(latin_axis) == len(cjk_axis) == 1
                and latin_axis[0].axisTag == cjk_axis[0].axisTag == "wght"
                and latin_axis[0].minValue == cjk_axis[0].minValue == 100
                and latin_axis[0].maxValue == cjk_axis[0].maxValue == 800
                and cjk_axis[0].defaultValue == 400
            ):
                cjk_axis[0].defaultValue = latin_axis[0].defaultValue
                if "avar" in merged_font:
                    extra["avar"] = deepcopy(merged_font["avar"])
                elif "avar" in extra:
                    del extra["avar"]
            merged_font, cjk_added_glyphs, cjk_added_codepoints = merge_vf(
                merged_font, extra
            )
        _reduce_cjk_variable_widths(merged_font, font_config, cjk_added_glyphs)
        _apply_cjk_variable_features(
            merged_font, entry, font_config, is_italic=is_italic
        )
        _postprocess_cjk_variable_font(
            merged_font, font_config, is_proportional=is_proportional
        )
        postscript_prefix = _update_cjk_variable_names(
            merged_font, entry, font_config, locale_suffix, is_italic
        )
        suffix = "-Italic" if is_italic else ""
        output_path = output_dir / f"{postscript_prefix}{suffix}[wght].ttf"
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


def _reduce_cjk_variable_widths(
    merged_font,
    font_config: ResolvedConfig,
    cjk_added_glyphs: list[str],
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


def _postprocess_cjk_variable_font(
    merged_font,
    font_config: ResolvedConfig,
    *,
    is_proportional: bool,
) -> None:
    recalculate_font_metrics(merged_font)
    merged_font.table("OS/2").xAvgCharWidth = font_config.get_target_width()
    if is_proportional:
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
    normalize_googlefonts_variable_names(merged_font, italic=is_italic)
    apply_cjk_meta_table(merged_font, *resolve_cjk_meta_params(entry))
    return postscript_prefix


def build(
    cfg: ResolvedConfig, layout: Layout, executor: Executor, outs: list[CJKOutput]
) -> int:
    """Merge one locale's variable CJK base into each profile in ``outs``."""
    bases = CJKBaseResolver(cfg, executor).resolve_variable_base(outs[0].entry)
    jobs = [job for out in outs for job in _profile_jobs(cfg, layout, out, bases)]
    return len(
        run_process_jobs(cfg.pool_size, _merge_cjk_variable_font_job, jobs, executor)
    )
