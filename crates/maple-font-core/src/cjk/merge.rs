use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

use fontoxide_pens::recording_pen::DecomposingRecordingPen;
use fontoxide_ttlib::pens::TtGlyphPen;
use fontoxide_ttlib::tables::glyf::Glyph;
use fontoxide_ttlib::tables::{Cmap, CmapSubtable, Fvar, Glyf, Gvar, Head, Hhea, Hmtx, Maxp, Os2};
use fontoxide_ttlib::{Font, GlyphOrder, GlyphSet, ReadOptions, Tag, WriteOptions};

use crate::PatchError;
use crate::cjk::transform::{CjkTransformConfig, apply_glyph_width_or_scale_in_place};
use crate::cjk::write_bytes_atomic;

pub(crate) use fontoxide_ttlib::tables::cmap::DEFAULT_CMAP_PREFERENCES as CMAP_PREFERENCES;
const HINT_TABLES: [&[u8; 4]; 3] = [b"fpgm", b"cvt ", b"prep"];

/// Result of merging glyphs missing from `base` out of `extra`.
#[derive(Debug, Clone)]
pub struct MergeResult {
    pub bytes: Vec<u8>,
    pub added_glyphs: Vec<String>,
    pub added_codepoints: usize,
}

/// Result of a file-backed merge where `bytes` is `None` when saved directly to disk.
#[derive(Debug, Clone)]
pub struct MergeFileResult {
    pub bytes: Option<Vec<u8>>,
    pub added_glyphs: Vec<String>,
    pub added_codepoints: usize,
}

/// Mirror `scripts/font_ops/merge.py::merge_ttfonts`.
pub fn merge_ttfonts(
    base_bytes: &[u8],
    extra_bytes: &[u8],
    remove_extra_overlaps: bool,
) -> Result<MergeResult, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut base = Font::read(base_bytes.to_vec(), read_opts.clone())?;
    let mut extra = Font::read(extra_bytes.to_vec(), read_opts)?;
    let (added_glyphs, added_codepoints) =
        merge_ttfonts_in_memory(&mut base, &mut extra, remove_extra_overlaps, None)?;
    let bytes = base.write(&WriteOptions::default())?;
    Ok(MergeResult {
        bytes,
        added_glyphs,
        added_codepoints,
    })
}

/// Read `base_path` and `extra_path` directly in Rust, merge, optionally run
/// `transform` in the same in-memory `Font`, and optionally write atomically to `output_path`.
pub fn merge_ttfonts_files(
    base_path: &Path,
    extra_path: &Path,
    remove_extra_overlaps: bool,
    transform: Option<&CjkTransformConfig>,
    output_path: Option<&Path>,
) -> Result<MergeFileResult, PatchError> {
    let base_bytes = fs::read(base_path).map_err(|e| {
        PatchError::InvalidConfig(format!("failed to read {}: {e}", base_path.display()))
    })?;
    let extra_bytes = fs::read(extra_path).map_err(|e| {
        PatchError::InvalidConfig(format!("failed to read {}: {e}", extra_path.display()))
    })?;
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut base = Font::read(base_bytes, read_opts.clone())?;
    let mut extra = Font::read(extra_bytes, read_opts)?;
    let (added_glyphs, added_codepoints) =
        merge_ttfonts_in_memory(&mut base, &mut extra, remove_extra_overlaps, transform)?;
    let bytes = base.write(&WriteOptions::default())?;
    let returned_bytes = if let Some(out) = output_path {
        write_bytes_atomic(out, &bytes)?;
        None
    } else {
        Some(bytes)
    };
    Ok(MergeFileResult {
        bytes: returned_bytes,
        added_glyphs,
        added_codepoints,
    })
}

fn merge_ttfonts_in_memory(
    base: &mut Font,
    extra: &mut Font,
    remove_extra_overlaps: bool,
    transform: Option<&CjkTransformConfig>,
) -> Result<(Vec<String>, usize), PatchError> {
    for (role, font) in [("base", &*base), ("extra", &*extra)] {
        if font.has::<Fvar>() || font.has::<Gvar>() {
            return Err(PatchError::InvalidConfig(format!(
                "merge_ttfonts requires static inputs; {role} is variable. Use merge_vf or merge_masters_into_vf, or instantiate a static font first."
            )));
        }
    }
    let base_upem = base.get::<Head>()?.map(|h| h.units_per_em);
    let extra_upem = extra.get::<Head>()?.map(|h| h.units_per_em);
    if let (Some(b), Some(e)) = (base_upem, extra_upem)
        && b != e
    {
        return Err(PatchError::InvalidConfig(format!(
            "Cannot merge fonts with mismatched unitsPerEm: base={b}, extra={e}"
        )));
    }
    if !base.has::<Glyf>() || !extra.has::<Glyf>() {
        return Err(PatchError::InvalidConfig(
            "merge_ttfonts requires glyf tables in both fonts".into(),
        ));
    }

    let base_order = base.glyph_order()?;
    let extra_order = extra.glyph_order()?;
    let (glyphs_to_add, rename_map, cmaps) =
        resolve_glyph_additions(base, extra, &base_order, &extra_order)?;
    if !glyphs_to_add.is_empty() && base.contains(Tag::new(b"vmtx")) {
        return Err(PatchError::InvalidConfig(
            "cannot add glyphs to a base font with vmtx: vertical metrics are not merged".into(),
        ));
    }
    let reverse_rename: BTreeMap<&str, &str> = rename_map
        .iter()
        .map(|(src, dst)| (dst.as_str(), src.as_str()))
        .collect();
    let source_names: Vec<String> = glyphs_to_add
        .iter()
        .map(|dst| {
            reverse_rename
                .get(dst.as_str())
                .copied()
                .unwrap_or(dst.as_str())
                .to_string()
        })
        .collect();

    if remove_extra_overlaps && !source_names.is_empty() {
        super::overlaps::remove_overlaps_in_place(extra, Some(source_names.clone()), true, false)?;
    }

    let strip_foreign_hints = !compatible_hint_programs(base, extra)?;
    let conflicting =
        find_conflicting_composites(base, extra, &base_order, &extra_order, &source_names)?;

    // Decompose conflicting composites before copying so their outlines don't
    // bind to base's different component glyphs.
    if !conflicting.is_empty() {
        let mut decomposed_glyphs: BTreeMap<u32, Glyph> = BTreeMap::new();
        {
            let glyph_set = GlyphSet::new(extra)?;
            for &extra_gid in &conflicting {
                let name = extra_order.name(extra_gid);
                let mut recorder = DecomposingRecordingPen::new(&glyph_set);
                glyph_set.draw(&name, &mut recorder)?;
                let mut tt_pen = TtGlyphPen::new(None);
                recorder.recording.replay(&mut tt_pen)?;
                let mut glyph = tt_pen.glyph(&extra_order)?;
                glyph.data = None;
                decomposed_glyphs.insert(extra_gid, glyph);
            }
        }
        if let Some(extra_glyf) = extra.get::<Glyf>()? {
            for (gid, glyph) in decomposed_glyphs {
                extra_glyf.glyphs.insert(gid, glyph);
            }
        }
    }

    let mut updated_order_names = base_order.names().to_vec();
    updated_order_names.extend(glyphs_to_add.iter().cloned());
    let updated_name_to_gid: BTreeMap<String, u32> = updated_order_names
        .iter()
        .enumerate()
        .map(|(i, n)| (n.clone(), i as u32))
        .collect();

    // Extract glyphs and metrics from `extra`, remapping any composite component GIDs
    // into `base`'s updated glyph order.
    let gid_map: Vec<_> = extra_order
        .names()
        .iter()
        .map(|name| {
            updated_name_to_gid
                .get(rename_map.get(name).unwrap_or(name))
                .copied()
        })
        .collect();
    for (dest_name, source_name) in glyphs_to_add.iter().zip(source_names.iter()) {
        let dest_gid = updated_name_to_gid[dest_name];
        let Some(src_gid) = extra_order.id(source_name) else {
            continue;
        };
        let mut glyph = match extra.get::<Glyf>()? {
            Some(extra_glyf) => match extra_glyf.glyphs.remove(&src_gid) {
                Some(g) => g,
                None => continue,
            },
            None => continue,
        };
        glyph.data = None;
        if strip_foreign_hints {
            crate::cjk::clear_glyph_program(&mut glyph);
        }
        if glyph.is_composite() {
            for comp in &mut glyph.components {
                comp.glyph = gid_map
                    .get(comp.glyph as usize)
                    .copied()
                    .flatten()
                    .ok_or_else(|| {
                        PatchError::InvalidConfig(format!("missing component for {source_name}"))
                    })?;
            }
        }
        let metric = match extra.get::<Hmtx>()? {
            Some(extra_hmtx) => extra_hmtx.get(src_gid).unwrap_or((0, 0)),
            None => (0, 0),
        };
        if let Some(base_glyf) = base.get::<Glyf>()? {
            base_glyf.glyphs.insert(dest_gid, glyph);
        }
        if let Some(base_hmtx) = base.get::<Hmtx>()? {
            base_hmtx.set(dest_gid, metric);
        }
    }

    let glyph_count = updated_order_names.len() as u32;
    base.set_glyph_order(updated_order_names);
    if let Some(maxp) = base.get::<Maxp>()? {
        maxp.num_glyphs = glyph_count;
    }

    let added_codepoints = merge_cmap_entries(
        base,
        cmaps,
        &extra_order,
        &updated_name_to_gid,
        &glyphs_to_add,
        &rename_map,
    )?;

    if base.has::<Hhea>() {
        let h_metric_count = base.get::<Hmtx>()?.map(|h| h.metrics.len() as u32);
        if let Some(mut hhea) = base.get::<Hhea>()?.cloned() {
            if let Some(n) = h_metric_count {
                hhea.number_of_h_metrics = n;
            }
            hhea.recalc(base)?;
            base.insert(Box::new(hhea));
        }
    }

    if base.has::<Os2>() {
        let unicodes: BTreeSet<u32> = base
            .get::<Cmap>()?
            .map(|cmap| {
                cmap.tables
                    .iter()
                    .filter(|t| t.is_unicode() && !t.is_symbol() && t.format != 14)
                    .flat_map(|t| t.cmap.keys().copied())
                    .collect()
            })
            .unwrap_or_default();
        if let Some(os2) = base.get::<Os2>()? {
            os2.recalc_unicode_ranges(&unicodes, false)?;
            if os2.version >= 1 {
                os2.recalc_code_page_ranges(&unicodes, false)?;
            }
        }
    }

    if let Some(config) = transform {
        apply_glyph_width_or_scale_in_place(base, config)?;
    }

    Ok((glyphs_to_add, added_codepoints))
}

pub(crate) fn compatible_hint_programs(
    base: &mut Font,
    extra: &mut Font,
) -> Result<bool, PatchError> {
    for &raw_tag in &HINT_TABLES {
        let tag = Tag::new(raw_tag);
        let in_base = base.contains(tag);
        let in_extra = extra.contains(tag);
        if in_base != in_extra {
            return Ok(false);
        }
        if in_base && base.table_data(tag)? != extra.table_data(tag)? {
            return Ok(false);
        }
    }
    Ok(true)
}

pub(crate) fn allocate_disambiguated_name(name: &str, used: &BTreeSet<String>) -> String {
    let mut candidate = format!("{name}.extra");
    let mut index = 1usize;
    while used.contains(&candidate) {
        candidate = format!("{name}.extra{index}");
        index += 1;
    }
    candidate
}

#[derive(Default)]
pub(crate) struct MergeCmaps {
    base: BTreeMap<u32, u32>,
    extra: BTreeMap<u32, u32>,
}

pub(crate) fn resolve_glyph_additions(
    base: &mut Font,
    extra: &mut Font,
    base_order: &GlyphOrder,
    extra_order: &GlyphOrder,
) -> Result<(Vec<String>, BTreeMap<String, String>, MergeCmaps), PatchError> {
    let base_names: BTreeSet<String> = base_order.names().iter().cloned().collect();
    let mut used_names: BTreeSet<String> = base_names
        .iter()
        .chain(extra_order.names().iter())
        .cloned()
        .collect();

    let mut glyphs_to_add: Vec<String> = extra_order
        .names()
        .iter()
        .filter(|n| !base_names.contains(*n))
        .cloned()
        .collect();
    let mut rename_map: BTreeMap<String, String> = BTreeMap::new();

    let mut cmaps = MergeCmaps::default();
    if base.has::<Cmap>() && extra.has::<Cmap>() {
        cmaps.base = base.get_best_cmap(&CMAP_PREFERENCES)?.unwrap_or_default();
        cmaps.extra = extra.get_best_cmap(&CMAP_PREFERENCES)?.unwrap_or_default();
        cmaps.extra.retain(|cp, _| !cmaps.base.contains_key(cp));
        for &extra_gid in cmaps.extra.values() {
            let glyph_name = extra_order.name(extra_gid).into_owned();
            if base_names.contains(&glyph_name) && !rename_map.contains_key(&glyph_name) {
                let new_name = allocate_disambiguated_name(&glyph_name, &used_names);
                used_names.insert(new_name.clone());
                rename_map.insert(glyph_name, new_name.clone());
                glyphs_to_add.push(new_name);
            }
        }
    }
    Ok((glyphs_to_add, rename_map, cmaps))
}

fn find_conflicting_composites(
    base: &mut Font,
    extra: &mut Font,
    base_order: &GlyphOrder,
    extra_order: &GlyphOrder,
    source_names: &[String],
) -> Result<Vec<u32>, PatchError> {
    let base_names: BTreeSet<&str> = base_order.names().iter().map(String::as_str).collect();
    let mut checked: BTreeMap<String, bool> = BTreeMap::new();
    let mut conflicting: Vec<u32> = Vec::new();

    let candidates: Vec<(u32, Vec<u32>)> = match extra.get::<Glyf>()? {
        Some(extra_glyf) => source_names
            .iter()
            .filter_map(|name| extra_order.id(name))
            .filter_map(|gid| {
                let glyph = extra_glyf.glyphs.get(&gid)?;
                if !glyph.is_composite() {
                    return None;
                }
                let comp_gids = glyph.components.iter().map(|c| c.glyph).collect();
                Some((gid, comp_gids))
            })
            .collect(),
        None => return Ok(Vec::new()),
    };

    for (extra_gid, comp_gids) in candidates {
        let mut has_conflict = false;
        for comp_gid in comp_gids {
            let comp_name = extra_order.name(comp_gid).into_owned();
            if !base_names.contains(comp_name.as_str()) {
                continue;
            }
            let differs = match checked.get(&comp_name) {
                Some(&cached) => cached,
                None => {
                    let Some(base_comp_gid) = base_order.id(&comp_name) else {
                        continue;
                    };
                    let base_flat = base
                        .get::<Glyf>()?
                        .and_then(|g| g.coordinates(base_comp_gid, base_order, false).ok());
                    let extra_flat = extra
                        .get::<Glyf>()?
                        .and_then(|g| g.coordinates(comp_gid, extra_order, false).ok());
                    let result = base_flat != extra_flat;
                    checked.insert(comp_name, result);
                    result
                }
            };
            if differs {
                has_conflict = true;
            }
        }
        if has_conflict {
            conflicting.push(extra_gid);
        }
    }
    Ok(conflicting)
}

pub(crate) fn merge_cmap_entries(
    base: &mut Font,
    cmaps: MergeCmaps,
    extra_order: &GlyphOrder,
    updated_name_to_gid: &BTreeMap<String, u32>,
    glyphs_to_add: &[String],
    rename_map: &BTreeMap<String, String>,
) -> Result<usize, PatchError> {
    let allowed: BTreeSet<&str> = glyphs_to_add.iter().map(String::as_str).collect();
    let mut entries = BTreeMap::new();
    for (cp, extra_gid) in cmaps.extra {
        let glyph_name = extra_order.name(extra_gid);
        let target_name = rename_map
            .get(glyph_name.as_ref())
            .map(String::as_str)
            .unwrap_or(glyph_name.as_ref());
        if allowed.contains(target_name)
            && let Some(&dest_gid) = updated_name_to_gid.get(target_name)
        {
            entries.insert(cp, dest_gid);
        }
    }
    if entries.is_empty() {
        return Ok(0);
    }

    let Some(cmap) = base.get::<Cmap>()? else {
        return Ok(0);
    };
    let capacity = cmap
        .tables
        .iter()
        .filter(|t| t.is_unicode() && !t.is_symbol())
        .filter_map(|t| match t.format {
            0 => Some(0xFFu32),
            2 | 4 | 6 => Some(0xFFFFu32),
            10 | 12 | 13 => Some(0x10FFFFu32),
            _ => None,
        })
        .max();
    let needs_full = capacity.is_none_or(|max| {
        entries
            .iter()
            .any(|(&cp, &gid)| cp > max || (max == 0xFF && gid > 0xFF))
    });

    if needs_full {
        let mut full_map = cmaps.base;
        for table in &cmap.tables {
            if !table.is_unicode() || table.is_symbol() || !matches!(table.format, 0 | 2 | 4 | 6) {
                continue;
            }
            for (&cp, &gid) in table.cmap.iter() {
                full_map.entry(cp).or_insert(gid);
            }
        }
        entries.retain(|cp, _| !full_map.contains_key(cp));
        let mut full = CmapSubtable::new(12);
        full.platform_id = 3;
        full.plat_enc_id = 10;
        full.language = Some(0);
        *full.cmap_mut() = full_map;
        cmap.tables.push(full);
    }

    let mut merged: BTreeSet<u32> = BTreeSet::new();
    for table in &mut cmap.tables {
        if !table.is_unicode() || table.is_symbol() || table.format == 14 {
            continue;
        }
        let fmt = table.format;
        let map = table.cmap_mut();
        for (&cp, &gid) in &entries {
            let fits = match fmt {
                0 => cp <= 0xFF && gid <= 0xFF,
                2 | 4 | 6 => cp <= 0xFFFF,
                _ => true,
            };
            if fits {
                map.insert(cp, gid);
                merged.insert(cp);
            }
        }
    }
    Ok(merged.len())
}
