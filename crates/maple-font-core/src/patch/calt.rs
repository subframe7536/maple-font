use std::collections::{BTreeMap, BTreeSet};

use fontoxide_ttlib::ot::types::{
    ChainContextSubst, ChainContextSubstFormat3, ContextSubst, Coverage, ExtensionSubst, Lookup,
    LookupSubTable, SingleSubst, SubstLookupRecord,
};
use fontoxide_ttlib::tables::{Cmap, Gsub};
use fontoxide_ttlib::{Font, Tag};

use crate::PatchError;
use crate::config::{CustomTagRule, PatchConfig};

const DELIMITER_MAP: &[(char, &str)] = &[
    ('<', "sharp_start.bg"),
    ('>', "sharp_end.bg"),
    ('(', "circle_start.bg"),
    (')', "circle_end.bg"),
    ('[', "block_start.bg"),
    (']', "block_end.bg"),
];

fn delimiter_glyph_name(ch: char) -> Option<&'static str> {
    DELIMITER_MAP
        .iter()
        .find(|(c, _)| *c == ch)
        .map(|(_, name)| *name)
}

fn validate_custom_tag_rule(rule: &CustomTagRule) -> Result<(), String> {
    let source_chars: Vec<char> = rule.source.chars().collect();
    let target_chars: Vec<char> = rule.target.chars().collect();
    if source_chars.is_empty() {
        return Err("source must be non-empty".into());
    }
    if target_chars.is_empty() {
        return Err("target must be non-empty".into());
    }
    if source_chars.len() != target_chars.len() {
        return Err(format!(
            "length of source ({}) must equal length of target ({})",
            source_chars.len(),
            target_chars.len()
        ));
    }
    if target_chars.len() < 3 {
        return Err(
            "target must be at least 3 characters (delimiter + ASCII letters + delimiter)".into(),
        );
    }
    let first = target_chars[0];
    let last = target_chars[target_chars.len() - 1];
    if delimiter_glyph_name(first).is_none() || delimiter_glyph_name(last).is_none() {
        return Err(format!(
            "first and last characters of target must be one of < > ( ) [ ], got '{first}' and '{last}'"
        ));
    }
    for ch in &target_chars[1..target_chars.len() - 1] {
        if !ch.is_ascii_alphabetic() {
            return Err(format!(
                "middle characters of target must be ASCII letters, got '{ch}'"
            ));
        }
    }
    Ok(())
}

fn collect_output_gids(
    lookup_idx: u16,
    lookups: &[Option<Box<Lookup>>],
    visited: &mut BTreeSet<u16>,
    outputs: &mut BTreeSet<u32>,
) {
    if !visited.insert(lookup_idx) {
        return;
    }
    let Some(Some(lookup)) = lookups.get(lookup_idx as usize) else {
        return;
    };
    for sub in lookup.sub_table.iter().flatten() {
        collect_subtable_outputs(sub, lookups, visited, outputs);
    }
}

fn collect_subtable_outputs(
    sub: &LookupSubTable,
    lookups: &[Option<Box<Lookup>>],
    visited: &mut BTreeSet<u16>,
    outputs: &mut BTreeSet<u32>,
) {
    match sub {
        LookupSubTable::SingleSubst(single) => {
            outputs.extend(single.mapping.values().copied());
        }
        LookupSubTable::MultipleSubst(multi) => {
            for seq in multi.mapping.values() {
                outputs.extend(seq.iter().copied());
            }
        }
        LookupSubTable::AlternateSubst(alt) => {
            for seq in alt.alternates.values() {
                outputs.extend(seq.iter().copied());
            }
        }
        LookupSubTable::LigatureSubst(lig) => {
            for list in lig.ligatures.values() {
                outputs.extend(list.iter().map(|entry| entry.lig_glyph));
            }
        }
        LookupSubTable::ContextSubst(ctx) => {
            let records = match ctx {
                ContextSubst::Format1(c) => c
                    .sub_rule_set
                    .iter()
                    .flatten()
                    .flat_map(|s| s.sub_rule.iter().flatten())
                    .flat_map(|r| r.subst_lookup_record.iter())
                    .collect::<Vec<_>>(),
                ContextSubst::Format2(c) => c
                    .sub_class_set
                    .iter()
                    .flatten()
                    .flat_map(|s| s.sub_class_rule.iter().flatten())
                    .flat_map(|r| r.subst_lookup_record.iter())
                    .collect::<Vec<_>>(),
                ContextSubst::Format3(c) => c.subst_lookup_record.iter().collect(),
                _ => Vec::new(),
            };
            for rec in records {
                collect_output_gids(rec.lookup_list_index, lookups, visited, outputs);
            }
        }
        LookupSubTable::ChainContextSubst(ctx) => {
            let records = match ctx {
                ChainContextSubst::Format1(c) => c
                    .chain_sub_rule_set
                    .iter()
                    .flatten()
                    .flat_map(|s| s.chain_sub_rule.iter().flatten())
                    .flat_map(|r| r.subst_lookup_record.iter())
                    .collect::<Vec<_>>(),
                ChainContextSubst::Format2(c) => c
                    .chain_sub_class_set
                    .iter()
                    .flatten()
                    .flat_map(|s| s.chain_sub_class_rule.iter().flatten())
                    .flat_map(|r| r.subst_lookup_record.iter())
                    .collect::<Vec<_>>(),
                ChainContextSubst::Format3(c) => c.subst_lookup_record.iter().collect(),
                _ => Vec::new(),
            };
            for rec in records {
                collect_output_gids(rec.lookup_list_index, lookups, visited, outputs);
            }
        }
        LookupSubTable::ReverseChainSingleSubst(rev) => {
            if let fontoxide_ttlib::ot::types::ReverseChainSingleSubst::Format1(rev) = rev {
                outputs.extend(rev.substitute.iter().copied());
            }
        }
        LookupSubTable::ExtensionSubst(ExtensionSubst::Format1(ext)) => {
            if let Some(inner) = &ext.ext_sub_table {
                collect_subtable_outputs(inner, lookups, visited, outputs);
            }
        }
        _ => {}
    }
}

/// Remove built-in `tag_*.liga` lookups from `calt` when `config.remove_tag_liga` is set.
pub fn remove_calt_ligatures(
    font: &mut Font,
    config: &PatchConfig,
    warnings: &mut Vec<String>,
) -> Result<(), PatchError> {
    if !config.remove_tag_liga {
        return Ok(());
    }

    let glyph_order = font.glyph_order()?.names().to_vec();
    let mut targets = BTreeSet::new();
    for (gid, name) in glyph_order.iter().enumerate() {
        if name.starts_with("tag_") && (name.ends_with(".liga") || name.contains(".liga.")) {
            targets.insert(gid as u32);
        }
    }
    if targets.is_empty() {
        return Ok(());
    }

    let Some(gsub) = font.get::<Gsub>()? else {
        return Ok(());
    };
    let Some(lookup_list) = &gsub.table.lookup_list else {
        return Ok(());
    };
    let Some(feature_list) = &mut gsub.table.feature_list else {
        return Ok(());
    };

    let calt_tag = Tag::new(b"calt");
    let mut partial_warned = BTreeSet::new();
    for rec in &mut feature_list.feature_record {
        if rec.feature_tag != calt_tag {
            continue;
        }
        let Some(feature) = rec.feature.as_mut() else {
            continue;
        };
        let mut kept = Vec::with_capacity(feature.lookup_list_index.len());
        for &lookup_idx in &feature.lookup_list_index {
            let mut visited = BTreeSet::new();
            let mut outputs = BTreeSet::new();
            collect_output_gids(lookup_idx, &lookup_list.lookup, &mut visited, &mut outputs);
            let hits = outputs.iter().filter(|gid| targets.contains(gid)).count();
            if hits > 0 && hits == outputs.len() {
                continue;
            }
            if hits > 0 && partial_warned.insert(lookup_idx) {
                warnings.push(format!(
                    "Kept shared calt lookup {lookup_idx}: only {hits}/{} output glyphs match removal targets",
                    outputs.len()
                ));
            }
            kept.push(lookup_idx);
        }
        feature.lookup_list_index = kept;
        feature.lookup_count = Some(feature.lookup_list_index.len() as u32);
    }

    Ok(())
}

fn coverage_from_gids(mut gids: Vec<u32>) -> Option<Box<Coverage>> {
    gids.sort_unstable();
    gids.dedup();
    Some(Box::new(Coverage { glyphs: gids }))
}

fn build_lookup(lookup_type: u16, sub_table: LookupSubTable) -> Box<Lookup> {
    Box::new(Lookup {
        lookup_type,
        lookup_flag: 0,
        sub_table_count: Some(1),
        sub_table: vec![Some(Box::new(sub_table))],
        mark_filtering_set: 0,
    })
}

fn resolve_source_gids(
    ch: char,
    cmap: &BTreeMap<u32, u32>,
    glyph_order: &[String],
) -> Option<Vec<u32>> {
    if ch.is_ascii_alphabetic() {
        let upper = ch.to_ascii_uppercase();
        let lower = ch.to_ascii_lowercase();
        let upper_prefix = format!("{upper}.cv");
        let lower_prefix = format!("{lower}.cv");
        let mut gids = Vec::new();
        for (gid, name) in glyph_order.iter().enumerate() {
            if (name.len() == 1 && (name.starts_with(upper) || name.starts_with(lower)))
                || name.starts_with(&upper_prefix)
                || name.starts_with(&lower_prefix)
            {
                gids.push(gid as u32);
            }
        }
        gids.sort_unstable();
        gids.dedup();
        return (!gids.is_empty()).then_some(gids);
    }
    cmap.get(&(ch as u32)).copied().map(|gid| vec![gid])
}

fn resolve_target_gids(
    ch: char,
    glyph_order: &[String],
    name_to_gid: &BTreeMap<&str, u32>,
) -> Option<(u32, Vec<u32>)> {
    if let Some(name) = delimiter_glyph_name(ch) {
        let &gid = name_to_gid.get(name)?;
        return Some((gid, vec![gid]));
    }
    if ch.is_ascii_alphabetic() {
        let upper = ch.to_ascii_uppercase();
        let base_name = format!("{upper}.bg");
        let &base_gid = name_to_gid.get(base_name.as_str())?;
        let variant_prefix = format!("{base_name}.");
        let mut backtrack = vec![base_gid];
        for (gid, name) in glyph_order.iter().enumerate() {
            if name.starts_with(&variant_prefix) {
                backtrack.push(gid as u32);
            }
        }
        backtrack.sort_unstable();
        backtrack.dedup();
        return Some((base_gid, backtrack));
    }
    None
}

/// Inject `tag_custom` chaining contextual substitution rules into `calt`.
///
/// Mirrors `scripts/feature/calt/tag.py::tag_custom` using existing `.bg` glyphs.
/// Skipped with a warning when `remove_tag_liga` is enabled or `calt` is absent.
pub fn inject_custom_tags(
    font: &mut Font,
    config: &PatchConfig,
    warnings: &mut Vec<String>,
) -> Result<(), PatchError> {
    if config.custom_tag.is_empty() {
        return Ok(());
    }
    if config.remove_tag_liga {
        warnings.push("Skipped custom_tag: remove_tag_liga is enabled".into());
        return Ok(());
    }

    let glyph_order = font.glyph_order()?.names().to_vec();
    let mut name_to_gid = BTreeMap::new();
    for (gid, name) in glyph_order.iter().enumerate() {
        name_to_gid.insert(name.as_str(), gid as u32);
    }
    let cmap: BTreeMap<u32, u32> = match font.get::<Cmap>()? {
        Some(cmap) => cmap
            .get_best_cmap(&[(3, 10), (3, 1), (0, 4), (0, 3)])
            .cloned()
            .unwrap_or_default(),
        None => BTreeMap::new(),
    };

    let Some(gsub) = font.get::<Gsub>()? else {
        warnings.push("Skipped custom_tag: font has no GSUB table".into());
        return Ok(());
    };
    let Some(feature_list) = &mut gsub.table.feature_list else {
        warnings.push("Skipped custom_tag: GSUB has no FeatureList".into());
        return Ok(());
    };
    let calt_tag = Tag::new(b"calt");
    let has_calt = feature_list.feature_record.iter().any(|rec| {
        rec.feature_tag == calt_tag
            && rec
                .feature
                .as_ref()
                .is_some_and(|f| !f.lookup_list_index.is_empty())
    });
    if !has_calt {
        warnings.push("Skipped custom_tag: calt feature is absent or empty".into());
        return Ok(());
    }
    let Some(lookup_list) = &mut gsub.table.lookup_list else {
        warnings.push("Skipped custom_tag: GSUB has no LookupList".into());
        return Ok(());
    };

    let mut seen_signatures = BTreeSet::new();
    let mut added_lookups = Vec::new();

    for rule in &config.custom_tag {
        if let Err(err) = validate_custom_tag_rule(rule) {
            return Err(PatchError::InvalidConfig(format!(
                "custom_tag ('{}' -> '{}'): {err}",
                rule.source, rule.target
            )));
        }
        let signature: String = rule
            .source
            .chars()
            .map(|c| {
                if c.is_ascii_alphabetic() {
                    c.to_ascii_uppercase()
                } else {
                    c
                }
            })
            .collect();
        if !seen_signatures.insert(signature) {
            return Err(PatchError::InvalidConfig(format!(
                "custom_tag source '{}' conflicts with an earlier rule (case-insensitive match)",
                rule.source
            )));
        }

        let mut source_gids = Vec::with_capacity(rule.source.len());
        let mut target_entries = Vec::with_capacity(rule.target.len());
        let mut missing = None;

        for ch in rule.source.chars() {
            match resolve_source_gids(ch, &cmap, &glyph_order) {
                Some(gids) => source_gids.push(gids),
                None => {
                    missing = Some(format!("source glyph '{ch}'"));
                    break;
                }
            }
        }
        if missing.is_none() {
            for ch in rule.target.chars() {
                match resolve_target_gids(ch, &glyph_order, &name_to_gid) {
                    Some(entry) => target_entries.push(entry),
                    None => {
                        missing = Some(format!("background glyph for '{ch}'"));
                        break;
                    }
                }
            }
        }
        if let Some(reason) = missing {
            warnings.push(format!(
                "Skipped custom_tag '{}' -> '{}': missing {reason}",
                rule.source, rule.target
            ));
            continue;
        }

        for index in (0..source_gids.len()).rev() {
            let (target_gid, _) = &target_entries[index];
            let mut mapping = BTreeMap::new();
            for &src_gid in &source_gids[index] {
                mapping.insert(src_gid, *target_gid);
            }
            let single_idx = u16::try_from(lookup_list.lookup.len()).map_err(|_| {
                PatchError::InvalidConfig("GSUB LookupList exceeds u16 index limit".into())
            })?;
            lookup_list.lookup.push(Some(build_lookup(
                1,
                LookupSubTable::SingleSubst(SingleSubst {
                    mapping,
                    dont_share: false,
                }),
            )));

            // GSUB ChainContextSubst Format 3 stores backtrack coverages in reverse order.
            let backtrack_coverage: Vec<Option<Box<Coverage>>> = target_entries[..index]
                .iter()
                .rev()
                .map(|(_, gids)| coverage_from_gids(gids.clone()))
                .collect();
            let input_coverage = vec![coverage_from_gids(source_gids[index].clone())];
            let look_ahead_coverage: Vec<Option<Box<Coverage>>> = source_gids[index + 1..]
                .iter()
                .map(|gids| coverage_from_gids(gids.clone()))
                .collect();

            let chain_idx = u16::try_from(lookup_list.lookup.len()).map_err(|_| {
                PatchError::InvalidConfig("GSUB LookupList exceeds u16 index limit".into())
            })?;
            lookup_list.lookup.push(Some(build_lookup(
                6,
                LookupSubTable::ChainContextSubst(ChainContextSubst::Format3(
                    ChainContextSubstFormat3 {
                        backtrack_glyph_count: Some(backtrack_coverage.len() as u32),
                        backtrack_coverage,
                        input_glyph_count: Some(input_coverage.len() as u32),
                        input_coverage,
                        look_ahead_glyph_count: Some(look_ahead_coverage.len() as u32),
                        look_ahead_coverage,
                        subst_count: Some(1),
                        subst_lookup_record: vec![SubstLookupRecord {
                            sequence_index: 0,
                            lookup_list_index: single_idx,
                        }],
                        dont_share: false,
                    },
                )),
            )));
            added_lookups.push(chain_idx);
        }
    }

    if !added_lookups.is_empty() {
        lookup_list.lookup_count = Some(lookup_list.lookup.len() as u32);
        for rec in &mut feature_list.feature_record {
            if rec.feature_tag != calt_tag {
                continue;
            }
            if let Some(feature) = rec.feature.as_mut()
                && !feature.lookup_list_index.is_empty()
            {
                feature.lookup_list_index.extend(&added_lookups);
                feature.lookup_count = Some(feature.lookup_list_index.len() as u32);
            }
        }
    }

    Ok(())
}
