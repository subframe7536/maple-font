use std::collections::{BTreeMap, BTreeSet, HashMap};

use fontoxide_ttlib::ot::types::{
    ChainContextSubst, ClassDef, ContextSubst, Coverage, ExtensionSubst, Lookup, LookupList,
    LookupSubTable, PairPos, ReverseChainSingleSubst, SingleSubst,
};
use fontoxide_ttlib::ot::varmap::VarIdxMap;
use fontoxide_ttlib::tables::{
    Cff, Cff2, Glyf, Gpos, Gsub, Gvar, Hmtx, Hvar, Maxp, Post, Vmtx, Vvar,
};
use fontoxide_ttlib::{Font, Tag};

use crate::PatchError;
use crate::config::{FreezeStatus, OutlineFormat, PatchConfig};
use crate::patch::detect_outline_format;

const DEFAULT_LIVE_GSUB_FEATURES: &[&str] =
    &["calt", "ccmp", "clig", "liga", "locl", "rclt", "rlig"];

/// Swap `zero` and `zero.zero` outlines, metrics, and `gvar` deltas (if present).
pub fn swap_standard_zero(font: &mut Font, warnings: &mut Vec<String>) -> Result<(), PatchError> {
    let zero_gid = font.glyph_id("zero").ok();
    let slashed_gid = font.glyph_id("zero.zero").ok();
    let (Some(a), Some(b)) = (zero_gid, slashed_gid) else {
        warnings.push("Skipped standard_zero: glyph 'zero' or 'zero.zero' not found".into());
        return Ok(());
    };
    let format = detect_outline_format(font);
    let applied_metrics = match format {
        OutlineFormat::Glyf => bake_glyf(font, &[(a, b), (b, a)])?,
        OutlineFormat::Cff => {
            swap_cff_charstrings(font, a, b, false)?;
            vec![(a, b), (b, a)]
        }
        OutlineFormat::Cff2 => {
            swap_cff_charstrings(font, a, b, true)?;
            vec![(a, b), (b, a)]
        }
        OutlineFormat::Unknown => {
            warnings.push("Skipped standard_zero: unsupported outline format".into());
            return Ok(());
        }
    };
    copy_metrics(font, &applied_metrics)?;
    Ok(())
}

// Explicit pairs can be checked by glyph ID. For other positioning formats
// we cannot prove that changing a glyph's identity is safe.
fn positioned_glyphs(font: &mut Font) -> Result<Option<BTreeSet<u32>>, PatchError> {
    let mut glyphs = BTreeSet::new();
    if let Some(gpos) = font.get::<Gpos>()? {
        let Some(list) = &gpos.table.lookup_list else {
            return Ok(None);
        };
        for lookup in list.lookup.iter().flatten() {
            for sub in lookup.sub_table.iter().flatten() {
                let LookupSubTable::PairPos(PairPos::Format1(pair)) = sub.as_ref() else {
                    return Ok(None);
                };
                if let Some(coverage) = &pair.coverage {
                    glyphs.extend(&coverage.glyphs);
                }
                for set in pair.pair_set.iter().flatten() {
                    glyphs.extend(set.pair_value_record.iter().map(|r| r.second_glyph));
                }
            }
        }
    }
    Ok(Some(glyphs))
}

fn cov_contains_any(cov: &Option<Box<Coverage>>, a: u32, b: u32) -> bool {
    cov.as_ref()
        .is_some_and(|c| c.glyphs.contains(&a) || c.glyphs.contains(&b))
}

fn cov_distinguishes(cov: &Option<Box<Coverage>>, a: u32, b: u32) -> bool {
    cov.as_ref()
        .is_some_and(|c| c.glyphs.contains(&a) != c.glyphs.contains(&b))
}

fn class_distinguishes(cd: &Option<Box<ClassDef>>, a: u32, b: u32) -> bool {
    cd.as_ref().is_some_and(|d| {
        d.class_defs.get(&a).copied().unwrap_or(0) != d.class_defs.get(&b).copied().unwrap_or(0)
    })
}

// Return true if a later live GSUB subtable can behave differently when glyph
// `a` keeps its original GID instead of becoming `b`.
fn subtable_distinguishes_pair(sub: &LookupSubTable, a: u32, b: u32) -> bool {
    match sub {
        LookupSubTable::ExtensionSubst(ExtensionSubst::Format1(ext)) => ext
            .ext_sub_table
            .as_deref()
            .is_some_and(|inner| subtable_distinguishes_pair(inner, a, b)),
        LookupSubTable::SingleSubst(s) => s.mapping.get(&a) != s.mapping.get(&b),
        LookupSubTable::MultipleSubst(m) => m.mapping.get(&a) != m.mapping.get(&b),
        LookupSubTable::AlternateSubst(alt) => alt.alternates.get(&a) != alt.alternates.get(&b),
        LookupSubTable::LigatureSubst(lig) => {
            lig.ligatures.contains_key(&a)
                || lig.ligatures.contains_key(&b)
                || lig
                    .ligatures
                    .values()
                    .flatten()
                    .any(|l| l.component.contains(&a) || l.component.contains(&b))
        }
        LookupSubTable::ContextSubst(ContextSubst::Format1(c)) => {
            cov_contains_any(&c.coverage, a, b)
                || c.sub_rule_set
                    .iter()
                    .flatten()
                    .flat_map(|s| s.sub_rule.iter().flatten())
                    .any(|r| r.input.contains(&a) || r.input.contains(&b))
        }
        LookupSubTable::ContextSubst(ContextSubst::Format2(c)) => {
            cov_distinguishes(&c.coverage, a, b) || class_distinguishes(&c.class_def, a, b)
        }
        LookupSubTable::ContextSubst(ContextSubst::Format3(c)) => {
            c.coverage.iter().any(|cov| cov_distinguishes(cov, a, b))
        }
        LookupSubTable::ChainContextSubst(ChainContextSubst::Format1(c)) => {
            cov_contains_any(&c.coverage, a, b)
                || c.chain_sub_rule_set
                    .iter()
                    .flatten()
                    .flat_map(|s| s.chain_sub_rule.iter().flatten())
                    .any(|r| {
                        r.backtrack.contains(&a)
                            || r.backtrack.contains(&b)
                            || r.input.contains(&a)
                            || r.input.contains(&b)
                            || r.look_ahead.contains(&a)
                            || r.look_ahead.contains(&b)
                    })
        }
        LookupSubTable::ChainContextSubst(ChainContextSubst::Format2(c)) => {
            cov_distinguishes(&c.coverage, a, b)
                || class_distinguishes(&c.backtrack_class_def, a, b)
                || class_distinguishes(&c.input_class_def, a, b)
                || class_distinguishes(&c.look_ahead_class_def, a, b)
        }
        LookupSubTable::ChainContextSubst(ChainContextSubst::Format3(c)) => c
            .backtrack_coverage
            .iter()
            .chain(&c.input_coverage)
            .chain(&c.look_ahead_coverage)
            .any(|cov| cov_distinguishes(cov, a, b)),
        LookupSubTable::ReverseChainSingleSubst(ReverseChainSingleSubst::Format1(c)) => {
            cov_contains_any(&c.coverage, a, b)
                || c.backtrack_coverage
                    .iter()
                    .chain(&c.look_ahead_coverage)
                    .any(|cov| cov_distinguishes(cov, a, b))
        }
        _ => true,
    }
}

fn lookup_distinguishes_any(lookup: &Lookup, pairs: &[(u32, u32)]) -> bool {
    lookup.sub_table.iter().flatten().any(|sub| {
        pairs
            .iter()
            .any(|&(a, b)| subtable_distinguishes_pair(sub, a, b))
    })
}

/// Apply `feature_freeze` rules across TTF (`glyf` + `gvar`), OTF (`CFF ` / `CFF2`),
/// and OpenType `GSUB` tables (including `LookupType 7` extension single substitutions).
pub fn freeze_features(
    font: &mut Font,
    config: &PatchConfig,
    warnings: &mut Vec<String>,
) -> Result<(), PatchError> {
    if !font.has::<Gsub>() {
        return Ok(());
    }

    let moving_rules: BTreeSet<&str> = config.moving_rules.iter().map(String::as_str).collect();
    let calt_status = config
        .feature_freeze
        .get("calt")
        .copied()
        .unwrap_or(FreezeStatus::Ignore);
    let enable_calt = calt_status != FreezeStatus::Disable;

    let positioned = positioned_glyphs(font)?;
    let can_bake = detect_outline_format(font) != OutlineFormat::Unknown;
    let mut enabled = BTreeSet::new();
    let mut baking_tags = BTreeSet::new();
    let mut substitutions = Vec::new();
    let mut disable_tags: BTreeSet<String> = BTreeSet::new();

    if let Some(gsub) = font.get::<Gsub>()? {
        let Some(feature_list) = gsub.table.feature_list.as_mut() else {
            return Ok(());
        };
        let lookup_list = gsub.table.lookup_list.as_ref();

        if !enable_calt {
            for rec in &mut feature_list.feature_record {
                if rec.feature_tag == Tag::new(b"calt")
                    && let Some(feature) = rec.feature.as_mut()
                {
                    feature.lookup_list_index.clear();
                    feature.lookup_count = Some(0);
                }
            }
        }

        let has_calt = feature_list
            .feature_record
            .iter()
            .any(|rec| rec.feature_tag == Tag::new(b"calt") && rec.feature.is_some());
        let mut moved_lookup_indices = BTreeSet::new();

        for (tag, &status) in &config.feature_freeze {
            if tag == "calt" || status == FreezeStatus::Ignore {
                continue;
            }
            if status == FreezeStatus::Disable {
                disable_tags.insert(tag.clone());
                continue;
            }

            let matching_indices: Vec<u16> = feature_list
                .feature_record
                .iter()
                .filter(|rec| rec.feature_tag.to_string() == *tag)
                .filter_map(|rec| rec.feature.as_ref())
                .flat_map(|feat| feat.lookup_list_index.iter().copied())
                .collect();

            if matching_indices.is_empty() {
                continue;
            }

            if enable_calt && has_calt && moving_rules.contains(tag.as_str()) {
                moved_lookup_indices.extend(matching_indices);
            } else {
                if enable_calt && moving_rules.contains(tag.as_str()) {
                    warnings.push(format!(
                        "No calt destination for {tag}, checking whether the feature can be baked"
                    ));
                }
                // Baking keeps the input GID. It cannot provide intermediate
                // GIDs to contextual lookups or preserve GPOS matching.
                let supported = can_bake
                    && lookup_list.is_some_and(|lookups| {
                        matching_indices.iter().all(|&index| {
                            lookups
                                .lookup
                                .get(index as usize)
                                .and_then(Option::as_ref)
                                .is_some_and(|lookup| {
                                    !lookup.sub_table.is_empty()
                                        && lookup.sub_table.iter().all(|sub| {
                                            sub.as_deref().and_then(single_subst).is_some()
                                        })
                                })
                        })
                    });
                let reason = if !supported {
                    Some("unsupported or contextual lookups")
                } else if positioned.as_ref().is_none_or(|gids| {
                    !gids.is_empty()
                        && lookup_list.is_some_and(|list| {
                            collect_single_substitutions(
                                list,
                                &matching_indices.iter().copied().collect(),
                            )
                            .iter()
                            .any(|(a, b)| gids.contains(a) || gids.contains(b))
                        })
                }) {
                    Some("GPOS may depend on substituted glyph IDs")
                } else {
                    None
                };
                if let Some(reason) = reason {
                    warnings.push(format!("Skipped freezing {tag}: {reason}"));
                } else {
                    baking_tags.insert(tag.as_str());
                }
            }
        }

        // Shared substitutions are safe only if applying the lookup again
        // cannot reach a glyph whose outline is also being replaced.
        let candidates: BTreeSet<_> = feature_list
            .feature_record
            .iter()
            .filter(|r| baking_tags.contains(r.feature_tag.to_string().as_str()))
            .filter_map(|r| r.feature.as_ref())
            .flat_map(|f| f.lookup_list_index.iter().copied())
            .collect();
        let mut mappings: HashMap<u16, Vec<(u32, u32)>> = HashMap::new();
        let mut unsafe_shared = BTreeSet::new();
        if let Some(list) = lookup_list {
            for &i in &candidates {
                mappings.insert(i, collect_single_substitutions(list, &BTreeSet::from([i])));
            }
            let replaced: BTreeSet<_> = mappings
                .values()
                .flat_map(|pairs| pairs.iter().map(|&(a, _)| a))
                .collect();
            for (&i, pairs) in &mappings {
                if pairs.iter().any(|(_, b)| replaced.contains(b)) {
                    unsafe_shared.insert(i);
                }
            }
        }
        while !baking_tags.is_empty() {
            let live: BTreeSet<_> = feature_list
                .feature_record
                .iter()
                .filter(|r| {
                    let tag = r.feature_tag.to_string();
                    !baking_tags.contains(tag.as_str()) && !disable_tags.contains(&tag)
                })
                .filter_map(|r| r.feature.as_ref())
                .flat_map(|f| f.lookup_list_index.iter().copied())
                .collect();
            let mut live_default: BTreeSet<_> = feature_list
                .feature_record
                .iter()
                .filter(|r| {
                    let tag = r.feature_tag.to_string();
                    DEFAULT_LIVE_GSUB_FEATURES.contains(&tag.as_str())
                        && !baking_tags.contains(tag.as_str())
                        && !disable_tags.contains(&tag)
                })
                .filter_map(|r| r.feature.as_ref())
                .flat_map(|f| f.lookup_list_index.iter().copied())
                .collect();
            if enable_calt && has_calt {
                live_default.extend(moved_lookup_indices.iter().copied());
            }
            let before = baking_tags.len();
            let active_baking: Vec<&str> = baking_tags.iter().copied().collect();
            for tag in active_baking {
                let tag_indices: BTreeSet<u16> = feature_list
                    .feature_record
                    .iter()
                    .filter(|r| r.feature_tag.to_string() == tag)
                    .filter_map(|r| r.feature.as_ref())
                    .flat_map(|f| f.lookup_list_index.iter().copied())
                    .collect();
                if tag_indices
                    .iter()
                    .any(|i| live.contains(i) && unsafe_shared.contains(i))
                {
                    baking_tags.remove(tag);
                    warnings.push(format!("Skipped freezing {tag}: shared GSUB lookup"));
                    continue;
                }
                if let Some(list) = lookup_list {
                    let blocked = tag_indices.iter().any(|&bake_idx| {
                        let Some(pairs) = mappings.get(&bake_idx) else {
                            return false;
                        };
                        !pairs.is_empty()
                            && live_default.iter().any(|&idx| {
                                idx > bake_idx
                                    && !tag_indices.contains(&idx)
                                    && list
                                        .lookup
                                        .get(idx as usize)
                                        .and_then(Option::as_ref)
                                        .is_some_and(|l| lookup_distinguishes_any(l, pairs))
                            })
                    });
                    if blocked {
                        baking_tags.remove(tag);
                        warnings.push(format!(
                            "Skipped freezing {tag}: live GSUB lookup depends on substituted glyph IDs"
                        ));
                    }
                }
            }
            if baking_tags.len() == before {
                break;
            }
        }
        for rec in &feature_list.feature_record {
            if baking_tags.contains(rec.feature_tag.to_string().as_str())
                && let Some(feature) = &rec.feature
            {
                enabled.extend(feature.lookup_list_index.iter().copied());
            }
        }
        if let Some(lookups) = lookup_list {
            substitutions = collect_single_substitutions(lookups, &enabled);
        }
        moved_lookup_indices.retain(|index| !enabled.contains(index));
        if !moved_lookup_indices.is_empty() {
            for rec in &mut feature_list.feature_record {
                if rec.feature_tag == Tag::new(b"calt")
                    && let Some(feature) = rec.feature.as_mut()
                {
                    for index in &moved_lookup_indices {
                        if !feature.lookup_list_index.contains(index) {
                            feature.lookup_list_index.push(*index);
                        }
                    }
                    feature.lookup_count = Some(feature.lookup_list_index.len() as u32);
                }
            }
        }

        for rec in &mut feature_list.feature_record {
            let tag = rec.feature_tag.to_string();
            let Some(feature) = rec.feature.as_mut() else {
                continue;
            };
            if disable_tags.contains(&tag) || baking_tags.contains(tag.as_str()) {
                feature.lookup_list_index.clear();
            } else {
                continue;
            }
            feature.lookup_count = Some(feature.lookup_list_index.len() as u32);
        }
    }

    if !substitutions.is_empty() {
        bake_substitutions(font, &substitutions, warnings)?;
    }
    Ok(())
}

fn single_subst(sub: &LookupSubTable) -> Option<&SingleSubst> {
    let inner = match sub {
        LookupSubTable::ExtensionSubst(ExtensionSubst::Format1(ext))
            if ext.extension_lookup_type == 1 =>
        {
            ext.ext_sub_table.as_deref()?
        }
        other => other,
    };
    match inner {
        LookupSubTable::SingleSubst(single) => Some(single),
        _ => None,
    }
}

fn collect_single_substitutions(
    lookup_list: &LookupList,
    lookup_indices: &BTreeSet<u16>,
) -> Vec<(u32, u32)> {
    // Apply lookups in LookupList order. Within a lookup the first matching
    // subtable wins and every replacement reads the same pre-lookup state.
    let mut result = BTreeMap::new();
    for &index in lookup_indices {
        let Some(Some(lookup)) = lookup_list.lookup.get(index as usize) else {
            continue;
        };
        let mut step = BTreeMap::new();
        for single in lookup
            .sub_table
            .iter()
            .filter_map(|sub| sub.as_deref().and_then(single_subst))
        {
            for (&src, &dst) in &single.mapping {
                step.entry(src).or_insert(dst);
            }
        }
        for target in result.values_mut() {
            if let Some(&next) = step.get(target) {
                *target = next;
            }
        }
        for (src, dst) in step {
            result.entry(src).or_insert(dst);
        }
    }
    result.into_iter().filter(|(a, b)| a != b).collect()
}

fn bake_substitutions(
    font: &mut Font,
    substitutions: &[(u32, u32)],
    warnings: &mut Vec<String>,
) -> Result<(), PatchError> {
    let format = detect_outline_format(font);
    let mut applied_metrics: Vec<(u32, u32)> = Vec::with_capacity(substitutions.len());

    match format {
        OutlineFormat::Glyf => {
            applied_metrics = bake_glyf(font, substitutions)?;
        }
        OutlineFormat::Cff => {
            copy_cff_substitutions(font, substitutions, false, &mut applied_metrics)?;
        }
        OutlineFormat::Cff2 => {
            copy_cff_substitutions(font, substitutions, true, &mut applied_metrics)?;
        }
        OutlineFormat::Unknown => {
            warnings.push("Skipped glyph baking: unsupported outline format".into());
            return Ok(());
        }
    }

    copy_metrics(font, &applied_metrics)?;
    Ok(())
}

// Absent advance maps use (outer=0, inner=gid). Absent side-bearing
// maps instead mean no deltas. Snapshot before applying simultaneous swaps.
fn copy_delta_map(
    map: &mut Option<Box<VarIdxMap>>,
    implicit_advance: bool,
    count: u32,
    copies: &[(u32, u32)],
) -> Result<(), PatchError> {
    if implicit_advance && map.is_none() {
        *map = Some(Box::new(VarIdxMap {
            mapping: (0..count).map(|gid| (gid, u64::from(gid))).collect(),
        }));
    }
    if let Some(map) = map {
        // Explicit DeltaSetIndexMaps may omit trailing GIDs, which reuse the last entry.
        if let Some((&max_gid, &last_index)) = map.mapping.iter().max_by_key(|&(&gid, _)| gid) {
            for gid in (max_gid + 1)..count {
                map.mapping.insert(gid, last_index);
            }
        }
        let mut updates = Vec::with_capacity(copies.len());
        for &(dst, src) in copies {
            let index = map.mapping.get(&src).ok_or_else(|| {
                PatchError::InvalidConfig(format!("missing metric variation index for glyph {src}"))
            })?;
            updates.push((dst, *index));
        }
        map.mapping.extend(updates);
    }
    Ok(())
}

fn copy_metrics(font: &mut Font, applied_metrics: &[(u32, u32)]) -> Result<(), PatchError> {
    if applied_metrics.is_empty() {
        return Ok(());
    }
    let count = font.glyph_order()?.len() as u32;
    if let Some(h) = font.get::<Hvar>()? {
        copy_delta_map(&mut h.adv_width_map, true, count, applied_metrics)?;
        copy_delta_map(&mut h.lsb_map, false, count, applied_metrics)?;
        copy_delta_map(&mut h.rsb_map, false, count, applied_metrics)?;
    }
    if let Some(v) = font.get::<Vvar>()? {
        copy_delta_map(&mut v.adv_height_map, true, count, applied_metrics)?;
        copy_delta_map(&mut v.tsb_map, false, count, applied_metrics)?;
        copy_delta_map(&mut v.bsb_map, false, count, applied_metrics)?;
        copy_delta_map(&mut v.v_org_map, false, count, applied_metrics)?;
    }
    if let Some(hmtx) = font.get::<Hmtx>()? {
        let metrics: Vec<_> = applied_metrics
            .iter()
            .filter_map(|&(dst, src)| hmtx.get(src).map(|m| (dst, m)))
            .collect();
        for (gid, m) in metrics {
            hmtx.set(gid, m);
        }
    }
    if let Some(vmtx) = font.get::<Vmtx>()? {
        let metrics: Vec<_> = applied_metrics
            .iter()
            .filter_map(|&(dst, src)| vmtx.get(src).map(|m| (dst, m)))
            .collect();
        for (gid, m) in metrics {
            vmtx.set(gid, m);
        }
    }
    Ok(())
}

fn bake_glyf(font: &mut Font, substitutions: &[(u32, u32)]) -> Result<Vec<(u32, u32)>, PatchError> {
    let order = font.glyph_order()?;
    // gvar decoding depends on the original contour/component counts.
    font.get::<Gvar>()?;
    let Some(glyf) = font.get::<Glyf>()? else {
        return Ok(Vec::new());
    };
    let mut copies: Vec<_> = substitutions
        .iter()
        .copied()
        .filter(|(dst, src)| glyf.glyphs.contains_key(dst) && glyf.glyphs.contains_key(src))
        .collect();

    // Redirect every direct parent to a private original, even when the
    // selected alternate is simple. Higher ancestors keep the same parent.
    let replaced: BTreeSet<_> = copies.iter().map(|&(dst, _)| dst).collect();
    for (&gid, glyph) in &glyf.glyphs {
        if !replaced.contains(&gid) && glyph.components.iter().any(|c| replaced.contains(&c.glyph))
        {
            copies.push((gid, gid));
        }
    }

    let mut private = BTreeMap::new();
    let mut pending = Vec::new();
    let mut i = 0;
    while i < copies.len() {
        let (dst, src) = copies[i];
        i += 1;
        let mut glyph = glyf
            .glyphs
            .get(&src)
            .ok_or_else(|| PatchError::InvalidConfig(format!("missing component {src}")))?
            .clone();
        glyph.data = None;
        for comp in &mut glyph.components {
            if replaced.contains(&comp.glyph) {
                let next = (order.names().len() + private.len()) as u32;
                comp.glyph = *private.entry(comp.glyph).or_insert_with(|| {
                    copies.push((next, comp.glyph));
                    next
                });
            }
        }
        pending.push((dst, glyph));
    }
    glyf.glyphs.extend(pending);
    if let Some(gvar) = font.get::<Gvar>()? {
        let positions: HashMap<_, _> = gvar
            .variations
            .iter()
            .enumerate()
            .map(|(index, (gid, _))| (*gid, index))
            .collect();
        let vars: Vec<_> = copies
            .iter()
            .filter(|(dst, src)| dst != src)
            .map(|&(dst, src)| {
                (
                    dst,
                    positions
                        .get(&src)
                        .map(|&i| gvar.variations[i].1.clone())
                        .unwrap_or_default(),
                )
            })
            .collect();
        let mut out_of_order = false;
        for (gid, v) in vars {
            if let Some(&i) = positions.get(&gid) {
                gvar.variations[i].1 = v;
            } else {
                if gvar.variations.last().is_some_and(|&(last, _)| gid < last) {
                    out_of_order = true;
                }
                gvar.variations.push((gid, v));
            }
        }
        if out_of_order {
            gvar.variations.sort_by_key(|&(gid, _)| gid);
        }
    }
    if !private.is_empty() {
        let mut names = order.names().to_vec();
        if names.len() + private.len() > u16::MAX as usize {
            return Err(PatchError::InvalidConfig(
                "too many glyphs after feature freeze".into(),
            ));
        }
        // Load per-glyph tables with their original glyph count before extending it.
        font.get::<Hmtx>()?;
        font.get::<Vmtx>()?;
        font.get::<Post>()?;
        font.get::<Hvar>()?;
        font.get::<Vvar>()?;
        for gid in names.len()..names.len() + private.len() {
            let mut name = format!("maple.private.{gid}");
            while order.id(&name).is_some() {
                name.push('_');
            }
            names.push(name);
        }
        if let Some(maxp) = font.get::<Maxp>()? {
            maxp.num_glyphs = names.len() as u32;
        }
        font.set_glyph_order(names);
    }
    Ok(copies)
}

fn copy_cff_substitutions(
    font: &mut Font,
    substitutions: &[(u32, u32)],
    is_cff2: bool,
    applied: &mut Vec<(u32, u32)>,
) -> Result<(), PatchError> {
    let order = font.glyph_order()?;
    let cff_set = if is_cff2 {
        font.get::<Cff2>()?.map(|t| &mut t.cff)
    } else {
        font.get::<Cff>()?.map(|t| &mut t.cff)
    };
    let Some(cff_set) = cff_set else {
        return Ok(());
    };
    let Some(top_dict) = cff_set.top_dicts.first_mut() else {
        return Ok(());
    };
    let top_fd_select = top_dict.fd_select.as_mut();
    let Some(char_strings) = top_dict.char_strings.as_mut() else {
        return Ok(());
    };

    // `fontoxide-ttlib` compiles `top_dict.fd_select.gid_array` when non-empty,
    // ignoring `char_strings.fd_select`, so both must be updated together.
    let mut top_gid_array = top_fd_select.map(|fd| &mut fd.gid_array);
    let mut pending = Vec::new();
    for &(old_gid, new_gid) in substitutions {
        let old_name = order.name(old_gid);
        let new_name = order.name(new_gid);
        let (Some(old_idx), Some(new_idx)) =
            (char_strings.index(&old_name), char_strings.index(&new_name))
        else {
            continue;
        };
        let fd = char_strings
            .fd_select
            .as_ref()
            .and_then(|a| a.get(new_idx))
            .copied();
        let top_fd = top_gid_array
            .as_deref()
            .and_then(|a| a.get(new_idx))
            .copied()
            .or(fd);
        pending.push((
            old_idx,
            char_strings.items[new_idx].clone(),
            char_strings.privates[new_idx].clone(),
            fd,
            top_fd,
        ));
        applied.push((old_gid, new_gid));
    }
    for (idx, cs, private, fd, top_fd) in pending {
        char_strings.items[idx] = cs;
        char_strings.privates[idx] = private;
        if let (Some(dest), Some(value)) = (
            char_strings.fd_select.as_mut().and_then(|a| a.get_mut(idx)),
            fd,
        ) {
            *dest = value;
        }
        if let (Some(dest), Some(value)) = (
            top_gid_array.as_deref_mut().and_then(|a| a.get_mut(idx)),
            top_fd,
        ) {
            *dest = value;
        }
    }
    Ok(())
}

fn swap_cff_charstrings(font: &mut Font, a: u32, b: u32, is_cff2: bool) -> Result<(), PatchError> {
    let order = font.glyph_order()?;
    let cff_set = if is_cff2 {
        font.get::<Cff2>()?.map(|t| &mut t.cff)
    } else {
        font.get::<Cff>()?.map(|t| &mut t.cff)
    };
    let Some(cff_set) = cff_set else {
        return Ok(());
    };
    let Some(top_dict) = cff_set.top_dicts.first_mut() else {
        return Ok(());
    };
    let top_fd_select = top_dict.fd_select.as_mut();
    let Some(char_strings) = top_dict.char_strings.as_mut() else {
        return Ok(());
    };
    let (Some(ia), Some(ib)) = (
        char_strings.index(&order.name(a)),
        char_strings.index(&order.name(b)),
    ) else {
        return Ok(());
    };
    char_strings.items.swap(ia, ib);
    char_strings.privates.swap(ia, ib);
    if let Some(fd_select) = char_strings.fd_select.as_mut()
        && ia < fd_select.len()
        && ib < fd_select.len()
    {
        fd_select.swap(ia, ib);
    }
    if let Some(fd_select) = top_fd_select
        && ia < fd_select.gid_array.len()
        && ib < fd_select.gid_array.len()
    {
        fd_select.gid_array.swap(ia, ib);
    }
    Ok(())
}
