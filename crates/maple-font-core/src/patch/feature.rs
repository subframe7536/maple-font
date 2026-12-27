use std::collections::{BTreeMap, BTreeSet};

use fontoxide_pens::recording_pen::DecomposingRecordingPen;
use fontoxide_ttlib::ot::types::{ExtensionSubst, LookupList, LookupSubTable};
use fontoxide_ttlib::pens::TtGlyphPen;
use fontoxide_ttlib::tables::{Cff, Cff2, Glyf, Gsub, Gvar, Hmtx};
use fontoxide_ttlib::{Font, GlyphSet, Tag};

use crate::PatchError;
use crate::config::{FreezeStatus, OutlineFormat, PatchConfig};
use crate::patch::detect_outline_format;

/// Swap `zero` and `zero.zero` outlines, metrics, and `gvar` deltas (if present).
pub fn swap_standard_zero(font: &mut Font, warnings: &mut Vec<String>) -> Result<(), PatchError> {
    let zero_gid = font.glyph_id("zero").ok();
    let slashed_gid = font.glyph_id("zero.zero").ok();
    let (Some(a), Some(b)) = (zero_gid, slashed_gid) else {
        warnings.push("Skipped standard_zero: glyph 'zero' or 'zero.zero' not found".into());
        return Ok(());
    };
    let format = detect_outline_format(font);
    match format {
        OutlineFormat::Glyf => {
            if let Some(glyf) = font.get::<Glyf>()?
                && let (Some(ga), Some(gb)) =
                    (glyf.glyphs.get(&a).cloned(), glyf.glyphs.get(&b).cloned())
            {
                let mut ga = ga;
                let mut gb = gb;
                ga.data = None;
                gb.data = None;
                glyf.glyphs.insert(a, gb);
                glyf.glyphs.insert(b, ga);
            }
            if let Some(gvar) = font.get::<Gvar>()? {
                let va = gvar.get(a).map(|v| v.to_vec());
                let vb = gvar.get(b).map(|v| v.to_vec());
                gvar.set(a, vb.unwrap_or_default());
                gvar.set(b, va.unwrap_or_default());
            }
        }
        OutlineFormat::Cff => {
            swap_cff_charstrings(font, a, b, false)?;
        }
        OutlineFormat::Cff2 => {
            swap_cff_charstrings(font, a, b, true)?;
        }
        OutlineFormat::Unknown => {
            warnings.push("Skipped standard_zero: unsupported outline format".into());
            return Ok(());
        }
    }
    if let Some(hmtx) = font.get::<Hmtx>()?
        && let (Some(ma), Some(mb)) = (hmtx.get(a), hmtx.get(b))
    {
        hmtx.set(a, mb);
        hmtx.set(b, ma);
    }
    Ok(())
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

    let mut substitutions: Vec<(u32, u32)> = Vec::new();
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

        let mut moved_lookup_indices: Vec<u16> = Vec::new();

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

            if enable_calt && moving_rules.contains(tag.as_str()) {
                moved_lookup_indices.extend(matching_indices);
            } else if let Some(lookups) = lookup_list {
                collect_single_substitutions(lookups, &matching_indices, &mut substitutions);
            }
        }

        if !moved_lookup_indices.is_empty() {
            for rec in &mut feature_list.feature_record {
                if rec.feature_tag == Tag::new(b"calt")
                    && let Some(feature) = rec.feature.as_mut()
                {
                    feature
                        .lookup_list_index
                        .extend(moved_lookup_indices.iter().copied());
                    feature.lookup_count = Some(feature.lookup_list_index.len() as u32);
                }
            }
        }

        for rec in &mut feature_list.feature_record {
            let tag = rec.feature_tag.to_string();
            if disable_tags.contains(&tag)
                && let Some(feature) = rec.feature.as_mut()
            {
                feature.lookup_list_index.clear();
                feature.lookup_count = Some(0);
            }
        }
    }

    if !substitutions.is_empty() {
        bake_substitutions(font, &substitutions, warnings)?;
    }
    Ok(())
}

fn collect_single_substitutions(
    lookup_list: &LookupList,
    lookup_indices: &[u16],
    out: &mut Vec<(u32, u32)>,
) {
    for &lookup_index in lookup_indices {
        let Some(Some(lookup)) = lookup_list.lookup.get(lookup_index as usize) else {
            continue;
        };
        if !matches!(lookup.lookup_type, 1 | 7) {
            continue;
        }
        for subtable in lookup.sub_table.iter().flatten() {
            match subtable.as_ref() {
                LookupSubTable::SingleSubst(single) => {
                    for (&src, &dst) in &single.mapping {
                        out.push((src, dst));
                    }
                }
                LookupSubTable::ExtensionSubst(ExtensionSubst::Format1(ext))
                    if ext.extension_lookup_type == 1 =>
                {
                    if let Some(inner) = ext.ext_sub_table.as_deref()
                        && let LookupSubTable::SingleSubst(single) = inner
                    {
                        for (&src, &dst) in &single.mapping {
                            out.push((src, dst));
                        }
                    }
                }
                _ => {}
            }
        }
    }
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
            let mut self_ref_targets: BTreeMap<u32, u32> = BTreeMap::new();
            let order = font.glyph_order()?;

            {
                let Some(glyf) = font.get::<Glyf>()? else {
                    return Ok(());
                };
                for &(old_gid, new_gid) in substitutions {
                    let Some(target) = glyf.glyphs.get(&new_gid) else {
                        continue;
                    };
                    if !glyf.glyphs.contains_key(&old_gid) {
                        continue;
                    }
                    if target.is_composite() && target.components.iter().any(|c| c.glyph == old_gid)
                    {
                        self_ref_targets.insert(old_gid, new_gid);
                    }
                }
            }

            // Decompose self-referential composites before mutating `glyf` so
            // `GlyphSet` sees the original component outlines.
            let mut decomposed: BTreeMap<u32, fontoxide_ttlib::tables::glyf::Glyph> =
                BTreeMap::new();
            if !self_ref_targets.is_empty() {
                let glyph_set = GlyphSet::new(font)?;
                for (&old_gid, &new_gid) in &self_ref_targets {
                    let name = order.name(new_gid);
                    let mut recorder = DecomposingRecordingPen::new(&glyph_set);
                    glyph_set.draw(&name, &mut recorder)?;
                    let mut tt_pen = TtGlyphPen::new(None);
                    recorder.recording.replay(&mut tt_pen)?;
                    let mut glyph = tt_pen.glyph(&order)?;
                    glyph.data = None;
                    decomposed.insert(old_gid, glyph);
                }
            }

            for &(old_gid, new_gid) in substitutions {
                let mut copied_glyph = false;
                let mut was_decomposed = false;
                if let Some(glyph) = decomposed.remove(&old_gid) {
                    if let Some(glyf) = font.get::<Glyf>()? {
                        glyf.glyphs.insert(old_gid, glyph);
                        copied_glyph = true;
                        was_decomposed = true;
                    }
                } else if let Some(glyf) = font.get::<Glyf>()?
                    && let Some(target) = glyf.glyphs.get(&new_gid).cloned()
                    && glyf.glyphs.contains_key(&old_gid)
                {
                    let mut target = target;
                    target.data = None;
                    glyf.glyphs.insert(old_gid, target);
                    copied_glyph = true;
                }

                if copied_glyph {
                    applied_metrics.push((old_gid, new_gid));
                    if let Some(gvar) = font.get::<Gvar>()? {
                        if was_decomposed {
                            // Clear stale component deltas after decomposing into contours.
                            gvar.set(old_gid, Vec::new());
                        } else {
                            let target_vars =
                                gvar.get(new_gid).map(|v| v.to_vec()).unwrap_or_default();
                            gvar.set(old_gid, target_vars);
                        }
                    }
                }
            }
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

    if let Some(hmtx) = font.get::<Hmtx>()? {
        for (old_gid, new_gid) in applied_metrics {
            if hmtx.get(old_gid).is_some()
                && let Some(target_metric) = hmtx.get(new_gid)
            {
                hmtx.set(old_gid, target_metric);
            }
        }
    }
    Ok(())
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
    for &(old_gid, new_gid) in substitutions {
        let old_name = order.name(old_gid);
        let new_name = order.name(new_gid);
        let (Some(old_idx), Some(new_idx)) =
            (char_strings.index(&old_name), char_strings.index(&new_name))
        else {
            continue;
        };
        let cs = char_strings.items[new_idx].clone();
        let private = char_strings.privates[new_idx].clone();
        char_strings.items[old_idx] = cs;
        char_strings.privates[old_idx] = private;
        if let Some(fd_select) = char_strings.fd_select.as_mut()
            && let Some(&fd) = fd_select.get(new_idx)
            && old_idx < fd_select.len()
        {
            fd_select[old_idx] = fd;
        }
        if let Some(gid_array) = top_gid_array.as_deref_mut()
            && let Some(&fd) = gid_array.get(new_idx)
            && old_idx < gid_array.len()
        {
            gid_array[old_idx] = fd;
        } else if let Some(gid_array) = top_gid_array.as_deref_mut()
            && let Some(fd_select) = char_strings.fd_select.as_ref()
            && let Some(&fd) = fd_select.get(new_idx)
            && old_idx < gid_array.len()
        {
            gid_array[old_idx] = fd;
        }
        applied.push((old_gid, new_gid));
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
