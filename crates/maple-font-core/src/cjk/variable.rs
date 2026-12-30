use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::sync::Arc;

use fontoxide_ttlib::ot::types::VarStore;
use fontoxide_ttlib::tables::glyf::{ComponentPlacement, Glyph, Number};
use fontoxide_ttlib::tables::tuple_variation::{Delta, TupleVariation};
use fontoxide_ttlib::tables::{
    Avar, Cmap, Fvar, Glyf, Gvar, Head, Hhea, Hmtx, Hvar, Maxp, Os2, Vmtx, Vvar,
};
use fontoxide_ttlib::{Font, GlyphOrder, ReadOptions, Tag, WriteOptions};

use crate::PatchError;
use crate::cjk::merge::{
    MergeFileResult, MergeResult, allocate_disambiguated_name, compatible_hint_programs,
    merge_cmap_entries, resolve_glyph_additions,
};
use crate::cjk::write_bytes_atomic;

const MIN_WEIGHT_SUPPORT: (f64, f64, f64) = (-1.0, -1.0, 0.0);
const MAX_WEIGHT_SUPPORT: (f64, f64, f64) = (0.0, 1.0, 1.0);

/// Mirror `scripts/font_ops/variable.py::merge_vf`.
///
/// Merges missing glyphs (including `gvar` variations and private copies of
/// shared composite children) from `extra_bytes` into `base_bytes`, validating
/// matching UPEM, `fvar` axes, and normalized `avar` mappings.
pub fn merge_vf(base_bytes: &[u8], extra_bytes: &[u8]) -> Result<MergeResult, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut base = Font::read(base_bytes.to_vec(), read_opts.clone())?;
    let mut extra = Font::read(extra_bytes.to_vec(), read_opts)?;
    let (added_glyphs, added_codepoints) = merge_vf_in_memory(&mut base, &mut extra, false)?;
    let bytes = base.write(&WriteOptions::default())?;
    Ok(MergeResult {
        bytes,
        added_glyphs,
        added_codepoints,
    })
}

/// Read variable fonts directly from disk, optionally align Maple's CJK `wght`
/// axis default/`avar` to `base`, merge, and optionally write atomically to `output_path`.
pub fn merge_vf_files(
    base_path: &Path,
    extra_path: &Path,
    output_path: Option<&Path>,
    align_cjk_wght_axis: bool,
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
        merge_vf_in_memory(&mut base, &mut extra, align_cjk_wght_axis)?;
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

fn align_cjk_weight_axis(base: &mut Font, extra: &mut Font) -> Result<(), PatchError> {
    let Some(latin_axis) = base.get::<Fvar>()?.and_then(|f| {
        if f.axes.len() == 1 {
            let a = &f.axes[0];
            Some((a.tag(), a.min_value, a.default_value, a.max_value))
        } else {
            None
        }
    }) else {
        return Ok(());
    };
    let should_align = extra.get::<Fvar>()?.is_some_and(|f| {
        if f.axes.len() != 1 {
            return false;
        }
        let a = &f.axes[0];
        a.tag() == Tag::new(b"wght")
            && latin_axis.0 == Tag::new(b"wght")
            && latin_axis.1 == 100.0
            && a.min_value == 100.0
            && latin_axis.3 == 800.0
            && a.max_value == 800.0
            && a.default_value == 400.0
    });
    if !should_align {
        return Ok(());
    }
    if let Some(extra_fvar) = extra.get::<Fvar>()? {
        extra_fvar.axes[0].default_value = latin_axis.2;
    }
    if let Some(base_avar) = base.get::<Avar>()?.cloned() {
        extra.insert(Box::new(base_avar));
    } else {
        extra.remove(Tag::new(b"avar"));
    }
    Ok(())
}

fn append_variable_glyph(
    base: &mut Font,
    gid: u32,
    glyph: Glyph,
    metric: (u16, i16),
    variations: Vec<TupleVariation>,
) -> Result<(), PatchError> {
    // Decode gvar against the original glyph order. All new GIDs follow the
    // original range, so no linear search through earlier tuples is needed.
    base.require::<Gvar>()?.variations.push((gid, variations));
    base.require::<Glyf>()?.glyphs.insert(gid, glyph);
    base.require::<Hmtx>()?.set(gid, metric);
    Ok(())
}

// An appended GID can alias the last mapped delta. Until metric maps are
// rebuilt across fonts, only discard tables whose entire delta store is zero.
fn check_metric_variations(font: &mut Font, role: &str) -> Result<(), PatchError> {
    let check = |tag: &str, store: Option<&VarStore>| -> Result<(), PatchError> {
        let store = store.filter(|s| s.format == 1).ok_or_else(|| {
            PatchError::InvalidConfig(format!("{role} has an unsupported {tag} variation store"))
        })?;
        if store
            .var_data
            .iter()
            .flatten()
            .any(|data| data.item.iter().flatten().any(|&delta| delta != 0))
        {
            return Err(PatchError::InvalidConfig(format!(
                "cannot merge new glyphs: {role} contains nonzero {tag} deltas"
            )));
        }
        Ok(())
    };
    let horizontal = font.has::<Hvar>();
    let vertical = font.has::<Vvar>();
    if !horizontal && !vertical {
        return Ok(());
    }
    if let Some(table) = font.get::<Hvar>()? {
        check("HVAR", table.var_store.as_deref())?;
    }
    if let Some(table) = font.get::<Vvar>()? {
        check("VVAR", table.var_store.as_deref())?;
    }
    // HarfBuzz prefers the metric table over gvar phantoms even when the
    // metric deltas are zero. Dropping it would expose a masked advance.
    if let Some(gvar) = font.get::<Gvar>()? {
        for (_, tuples) in &gvar.variations {
            for tuple in tuples {
                let [.., left, right, top, bottom] = tuple.coordinates.as_slice() else {
                    return Err(PatchError::InvalidConfig(format!(
                        "{role} is missing gvar phantom points"
                    )));
                };
                let xy = |point: &Option<Delta>| match *point {
                    Some(Delta::Point(x, y)) => (x.value(), y.value()),
                    _ => (0., 0.),
                };
                let tag = if horizontal && xy(left).0 != xy(right).0 {
                    "HVAR"
                } else if vertical && xy(top).1 != xy(bottom).1 {
                    "VVAR"
                } else {
                    continue;
                };
                return Err(PatchError::InvalidConfig(format!(
                    "cannot merge new glyphs: {role} {tag} masks a nonzero gvar advance"
                )));
            }
        }
    }
    Ok(())
}

fn check_base_merge_metrics(base: &mut Font) -> Result<(), PatchError> {
    check_metric_variations(base, "base font")?;
    if base.has::<Vmtx>() {
        return Err(PatchError::InvalidConfig(
            "cannot add glyphs to a base font with vmtx: vertical metrics are not merged".into(),
        ));
    }
    Ok(())
}

fn merge_vf_in_memory(
    base: &mut Font,
    extra: &mut Font,
    align_cjk_wght_axis: bool,
) -> Result<(Vec<String>, usize), PatchError> {
    if align_cjk_wght_axis {
        align_cjk_weight_axis(base, extra)?;
    }
    validate_vf_merge_inputs(base, extra)?;

    let base_order = base.glyph_order()?;
    let extra_order = extra.glyph_order()?;
    let (mut glyphs_to_add, mut rename_map, cmaps) =
        resolve_glyph_additions(base, extra, &base_order, &extra_order)?;
    if glyphs_to_add.is_empty() {
        return Ok((glyphs_to_add, 0));
    }
    check_base_merge_metrics(base)?;
    check_metric_variations(extra, "extra font")?;
    let reverse_rename: BTreeMap<String, String> = rename_map
        .iter()
        .map(|(src, dst)| (dst.clone(), src.clone()))
        .collect();
    let mut source_names: Vec<String> = glyphs_to_add
        .iter()
        .map(|dst| {
            reverse_rename
                .get(dst)
                .cloned()
                .unwrap_or_else(|| dst.clone())
        })
        .collect();

    // Privately copy shared composite components so composites retain their own
    // `gvar` variations rather than inheriting base's deltas.
    let shared: BTreeSet<String> = base_order.names().iter().cloned().collect();
    let mut used: BTreeSet<String> = shared
        .iter()
        .chain(extra_order.names().iter())
        .chain(glyphs_to_add.iter())
        .cloned()
        .collect();
    let mut idx = 0usize;
    while idx < source_names.len() {
        let name = source_names[idx].clone();
        idx += 1;
        let child_names: Vec<String> = match extra_order.id(&name) {
            Some(gid) => match extra.get::<Glyf>()? {
                Some(extra_glyf) => match extra_glyf.glyphs.get(&gid) {
                    Some(g) if g.is_composite() => g
                        .components
                        .iter()
                        .map(|c| extra_order.name(c.glyph).into_owned())
                        .collect(),
                    _ => Vec::new(),
                },
                None => Vec::new(),
            },
            None => Vec::new(),
        };
        for child in child_names {
            if shared.contains(&child) && !rename_map.contains_key(&child) {
                let private = allocate_disambiguated_name(&child, &used);
                used.insert(private.clone());
                rename_map.insert(child.clone(), private.clone());
                source_names.push(child);
                glyphs_to_add.push(private);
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

    let strip_foreign_hints = !compatible_hint_programs(base, extra)?;
    // Decode against the original glyf table. Gvar::get scans its vector for
    // every lookup, so index the variations once before transferring glyphs.
    let mut variations: BTreeMap<_, _> = std::mem::take(&mut extra.require::<Gvar>()?.variations)
        .into_iter()
        .collect();

    for (dest_name, source_name) in glyphs_to_add.iter().zip(source_names.iter()) {
        let dest_gid = updated_name_to_gid[dest_name];
        let Some(src_gid) = extra_order.id(source_name) else {
            continue;
        };
        let Some(mut glyph) = extra.get::<Glyf>()?.and_then(|g| g.glyphs.remove(&src_gid)) else {
            continue;
        };
        glyph.data = None;
        if strip_foreign_hints {
            crate::cjk::clear_glyph_program(&mut glyph);
        }
        if glyph.is_composite() {
            for comp in &mut glyph.components {
                let comp_name = extra_order.name(comp.glyph);
                let target_name = rename_map
                    .get(comp_name.as_ref())
                    .map(String::as_str)
                    .unwrap_or(comp_name.as_ref());
                comp.glyph = updated_name_to_gid
                    .get(target_name)
                    .copied()
                    .ok_or_else(|| {
                        PatchError::InvalidConfig(format!("missing component for {source_name}"))
                    })?;
            }
        }
        let metric = extra
            .get::<Hmtx>()?
            .and_then(|h| h.get(src_gid))
            .unwrap_or((0, 0));
        let vars = variations.remove(&src_gid).unwrap_or_default();

        append_variable_glyph(base, dest_gid, glyph, metric, vars)?;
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
    recalculate_font_metrics(base)?;
    base.remove(Tag::new(b"HVAR"));
    base.remove(Tag::new(b"VVAR"));

    Ok((glyphs_to_add, added_codepoints))
}

/// Mirror `scripts/font_ops/variable.py::merge_masters_into_vf` (also used for
/// static Nerd Font icons merged into variable fonts where min == regular == max).
pub fn merge_masters_into_vf(
    base_bytes: &[u8],
    min_bytes: &[u8],
    regular_bytes: &[u8],
    max_bytes: &[u8],
    axis_tag: &str,
) -> Result<MergeResult, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut base = Font::read(base_bytes.to_vec(), read_opts.clone())?;
    let (added_glyphs, added_codepoints) =
        merge_master_inputs(&mut base, [min_bytes, regular_bytes, max_bytes], axis_tag)?;
    let bytes = base.write(&WriteOptions::default())?;
    Ok(MergeResult {
        bytes,
        added_glyphs,
        added_codepoints,
    })
}

/// Read base and master fonts directly from disk (sharing identical paths),
/// merge masters into the variable font, and optionally write atomically to `output_path`.
pub fn merge_masters_into_vf_files(
    base_path: &Path,
    min_path: &Path,
    regular_path: &Path,
    max_path: &Path,
    axis_tag: &str,
    output_path: Option<&Path>,
) -> Result<MergeFileResult, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let base_bytes = fs::read(base_path).map_err(|e| {
        PatchError::InvalidConfig(format!("failed to read {}: {e}", base_path.display()))
    })?;
    let mut inputs = BTreeMap::new();
    for path in [min_path, regular_path, max_path] {
        if let std::collections::btree_map::Entry::Vacant(entry) = inputs.entry(path) {
            entry.insert(fs::read(path).map_err(|e| {
                PatchError::InvalidConfig(format!("failed to read {}: {e}", path.display()))
            })?);
        }
    }
    let mut base = Font::read(base_bytes, read_opts)?;
    let (added_glyphs, added_codepoints) = merge_master_inputs(
        &mut base,
        [min_path, regular_path, max_path].map(|p| inputs[p].as_slice()),
        axis_tag,
    )?;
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

// SCALED_COMPONENT_OFFSET and UNSCALED_COMPONENT_OFFSET change how the
// transform is applied to XY placement. gvar cannot vary these flags.
const OFFSET_SCALING_FLAGS: i64 = 0x0800 | 0x1000;

struct Endpoint {
    label: &'static str,
    order: Arc<GlyphOrder>,
    metrics: BTreeMap<u32, (u16, i16)>,
    font: Font,
}

impl Endpoint {
    fn coordinates(
        &mut self,
        name: &str,
        regular: &Glyph,
        regular_order: &GlyphOrder,
    ) -> Result<Vec<(f64, f64)>, PatchError> {
        let missing =
            || PatchError::InvalidConfig(format!("{} master missing glyph {name}", self.label));
        let gid = self.order.id(name).ok_or_else(missing)?;
        let glyf = self.font.require::<Glyf>()?;
        let g = glyf.glyphs.get(&gid).ok_or_else(missing)?;
        if g.number_of_contours != regular.number_of_contours
            || g.end_pts_of_contours != regular.end_pts_of_contours
            || !g
                .flags
                .iter()
                .map(|f| f & 1)
                .eq(regular.flags.iter().map(|f| f & 1))
            || g.components.len() != regular.components.len()
            || g.components.iter().zip(&regular.components).any(|(a, b)| {
                self.order.name(a.glyph) != regular_order.name(b.glyph)
                    || a.transform != b.transform
                    || (a.flags ^ b.flags) & OFFSET_SCALING_FLAGS != 0
                    || !matches!(
                        (&a.placement, &b.placement),
                        (
                            ComponentPlacement::Offset { .. },
                            ComponentPlacement::Offset { .. }
                        )
                    ) && a.placement != b.placement
            })
        {
            return Err(PatchError::InvalidConfig(format!(
                "{} master has incompatible topology for {name}",
                self.label
            )));
        }
        Ok(glyf
            .coordinates_and_controls(gid, &self.order, &self.metrics, None)?
            .0)
    }
}

fn merge_master_inputs(
    base: &mut Font,
    [min, regular, max]: [&[u8]; 3],
    axis_tag: &str,
) -> Result<(Vec<String>, usize), PatchError> {
    let read = |bytes: &[u8]| {
        Font::read(
            bytes,
            ReadOptions {
                recalc_timestamp: false,
                ..Default::default()
            },
        )
    };
    let regular_master = &mut read(regular)?;
    require_table::<Glyf>(base, "Base font", "glyf")?;
    require_table::<Hmtx>(base, "Base font", "hmtx")?;
    require_table::<Gvar>(base, "Base font", "gvar")?;
    require_table::<Cmap>(base, "Base font", "cmap")?;
    require_table::<Maxp>(base, "Base font", "maxp")?;

    let upem = base.require::<Head>()?.units_per_em;
    let validate = |font: &mut Font, label: &str| -> Result<(), PatchError> {
        require_table::<Glyf>(font, label, "glyf")?;
        require_table::<Hmtx>(font, label, "hmtx")?;
        if font.require::<Head>()?.units_per_em != upem {
            return Err(PatchError::InvalidConfig(format!(
                "{label} master unitsPerEm mismatch"
            )));
        }
        Ok(())
    };
    validate(regular_master, "Regular")?;
    require_table::<Cmap>(regular_master, "Regular", "cmap")?;
    // Static icons often use the same font for all three masters.
    let mut endpoints = Vec::new();
    let min_is_regular = min == regular;
    let max_is_regular = max == regular;
    for (label, bytes, shared) in [
        ("Min", min, min_is_regular),
        ("Max", max, max_is_regular || max == min),
    ] {
        if shared {
            continue;
        }
        let mut font = read(bytes)?;
        validate(&mut font, label)?;
        endpoints.push(Endpoint {
            label,
            order: font.glyph_order()?,
            metrics: std::mem::take(&mut font.require::<Hmtx>()?.metrics),
            font,
        });
    }
    let strip_foreign_hints = !compatible_hint_programs(base, regular_master)?;
    let base_order = base.glyph_order()?;
    let reg_order = regular_master.glyph_order()?;

    let (mut glyphs_to_add, mut rename_map, cmaps) =
        resolve_glyph_additions(base, regular_master, &base_order, &reg_order)?;
    if glyphs_to_add.is_empty() {
        return Ok((glyphs_to_add, 0));
    }
    check_base_merge_metrics(base)?;
    for (label, master) in std::iter::once(("Regular", &mut *regular_master)).chain(
        endpoints
            .iter_mut()
            .map(|endpoint| (endpoint.label, &mut endpoint.font)),
    ) {
        if master.has::<Fvar>() || master.has::<Gvar>() {
            return Err(PatchError::InvalidConfig(format!(
                "{label} master must be static; instantiate it or use merge_vf"
            )));
        }
        check_metric_variations(master, label)?;
    }
    let reverse_rename: BTreeMap<String, String> = rename_map
        .iter()
        .map(|(src, dst)| (dst.clone(), src.clone()))
        .collect();
    let mut source_names: Vec<String> = glyphs_to_add
        .iter()
        .map(|dst| {
            reverse_rename
                .get(dst)
                .cloned()
                .unwrap_or_else(|| dst.clone())
        })
        .collect();

    let shared: BTreeSet<String> = base_order.names().iter().cloned().collect();
    let mut used: BTreeSet<String> = shared
        .iter()
        .chain(reg_order.names().iter())
        .chain(glyphs_to_add.iter())
        .cloned()
        .collect();
    let mut idx = 0usize;
    while idx < source_names.len() {
        let name = source_names[idx].clone();
        idx += 1;
        let child_names: Vec<String> = match reg_order.id(&name) {
            Some(gid) => match regular_master.get::<Glyf>()? {
                Some(reg_glyf) => match reg_glyf.glyphs.get(&gid) {
                    Some(g) if g.is_composite() => g
                        .components
                        .iter()
                        .map(|c| reg_order.name(c.glyph).into_owned())
                        .collect(),
                    _ => Vec::new(),
                },
                None => Vec::new(),
            },
            None => Vec::new(),
        };
        for child in child_names {
            if shared.contains(&child) && !rename_map.contains_key(&child) {
                let private = allocate_disambiguated_name(&child, &used);
                used.insert(private.clone());
                rename_map.insert(child.clone(), private.clone());
                source_names.push(child);
                glyphs_to_add.push(private);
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

    let reg_h_metrics = std::mem::take(&mut regular_master.require::<Hmtx>()?.metrics);
    let mut pending_vars = Vec::with_capacity(glyphs_to_add.len());

    // Compute all master deltas while regular_master.glyf still contains every component.
    for (dest_name, source_name) in glyphs_to_add.iter().zip(source_names.iter()) {
        let dest_gid = updated_name_to_gid[dest_name];
        let Some(reg_gid) = reg_order.id(source_name) else {
            continue;
        };
        let glyf = regular_master.require::<Glyf>()?;
        let vars = if endpoints.is_empty() {
            Vec::new()
        } else {
            let regular_coords = glyf
                .coordinates_and_controls(reg_gid, &reg_order, &reg_h_metrics, None)?
                .0;
            let glyph = glyf.glyphs.get(&reg_gid).ok_or_else(|| {
                PatchError::InvalidConfig(format!("missing Regular glyph {source_name}"))
            })?;
            let coords = endpoints
                .iter_mut()
                .map(|master| master.coordinates(source_name, glyph, &reg_order))
                .collect::<Result<Vec<_>, _>>()?;
            let min_coords = if min_is_regular {
                &regular_coords
            } else {
                &coords[0]
            };
            let max_coords = if max_is_regular {
                &regular_coords
            } else {
                &coords[coords.len() - 1]
            };
            build_weight_variations(&regular_coords, min_coords, max_coords, dest_name, axis_tag)?
        };
        pending_vars.push((dest_gid, reg_gid, source_name, vars));
    }

    for (dest_gid, reg_gid, source_name, vars) in pending_vars {
        let glyf = regular_master.require::<Glyf>()?;
        let mut glyph = glyf.glyphs.remove(&reg_gid).ok_or_else(|| {
            PatchError::InvalidConfig(format!("missing Regular glyph {source_name}"))
        })?;
        glyph.data = None;
        if strip_foreign_hints {
            crate::cjk::clear_glyph_program(&mut glyph);
        }
        if glyph.is_composite() {
            for comp in &mut glyph.components {
                let comp_name = reg_order.name(comp.glyph);
                let target_name = rename_map
                    .get(comp_name.as_ref())
                    .map(String::as_str)
                    .unwrap_or(comp_name.as_ref());
                comp.glyph = updated_name_to_gid
                    .get(target_name)
                    .copied()
                    .ok_or_else(|| {
                        PatchError::InvalidConfig(format!("missing component for {source_name}"))
                    })?;
            }
        }
        let metric = reg_h_metrics.get(&reg_gid).copied().unwrap_or((0, 0));

        append_variable_glyph(base, dest_gid, glyph, metric, vars)?;
    }

    let glyph_count = updated_order_names.len() as u32;
    base.set_glyph_order(updated_order_names);
    if let Some(maxp) = base.get::<Maxp>()? {
        maxp.num_glyphs = glyph_count;
    }

    let added_codepoints = merge_cmap_entries(
        base,
        cmaps,
        &reg_order,
        &updated_name_to_gid,
        &glyphs_to_add,
        &rename_map,
    )?;
    if added_codepoints != 0 {
        recalculate_os2_ranges(base)?;
    }
    base.remove(Tag::new(b"HVAR"));
    base.remove(Tag::new(b"VVAR"));

    Ok((glyphs_to_add, added_codepoints))
}

fn build_weight_variations(
    default_coords: &[(f64, f64)],
    min_coords: &[(f64, f64)],
    max_coords: &[(f64, f64)],
    glyph_name: &str,
    axis_tag: &str,
) -> Result<Vec<TupleVariation>, PatchError> {
    if default_coords.len() != min_coords.len() || default_coords.len() != max_coords.len() {
        return Err(PatchError::InvalidConfig(format!(
            "Point count mismatch for {glyph_name}: default={}, min={}, max={}",
            default_coords.len(),
            min_coords.len(),
            max_coords.len()
        )));
    }
    let mut variations = Vec::new();
    for (coords, support) in [
        (min_coords, MIN_WEIGHT_SUPPORT),
        (max_coords, MAX_WEIGHT_SUPPORT),
    ] {
        // coordinates_and_controls returns coordinates rounded to integer units.
        if coords == default_coords {
            continue;
        }
        let coordinates = default_coords
            .iter()
            .zip(coords)
            .map(|(&(fx, fy), &(tx, ty))| {
                Some(Delta::Point(
                    Number::Int((tx - fx) as i64),
                    Number::Int((ty - fy) as i64),
                ))
            })
            .collect();
        variations.push(TupleVariation {
            axes: BTreeMap::from([(axis_tag.to_owned(), support)]),
            coordinates,
        });
    }
    Ok(variations)
}

fn require_table<T: fontoxide_ttlib::TableType>(
    font: &Font,
    role: &str,
    name: &str,
) -> Result<(), PatchError> {
    if !font.has::<T>() {
        return Err(PatchError::InvalidConfig(format!(
            "{role} is missing required table: {name}"
        )));
    }
    Ok(())
}

fn validate_vf_merge_inputs(base: &mut Font, extra: &mut Font) -> Result<(), PatchError> {
    for (role, font) in [("Base font", &*base), ("Extra font", &*extra)] {
        require_table::<Glyf>(font, role, "glyf")?;
        require_table::<Hmtx>(font, role, "hmtx")?;
        require_table::<Gvar>(font, role, "gvar")?;
        require_table::<Cmap>(font, role, "cmap")?;
        require_table::<Fvar>(font, role, "fvar")?;
        require_table::<Head>(font, role, "head")?;
        require_table::<Maxp>(font, role, "maxp")?;
    }

    let base_upem = base.get::<Head>()?.map(|h| h.units_per_em);
    let extra_upem = extra.get::<Head>()?.map(|h| h.units_per_em);
    if base_upem != extra_upem {
        return Err(PatchError::InvalidConfig(format!(
            "Cannot merge fonts with different UPEM values: {base_upem:?} != {extra_upem:?}"
        )));
    }

    let base_axes: Vec<(Tag, f64, f64, f64)> = base
        .get::<Fvar>()?
        .map(|f| {
            f.axes
                .iter()
                .map(|a| (a.tag(), a.min_value, a.default_value, a.max_value))
                .collect()
        })
        .unwrap_or_default();
    let extra_axes: Vec<(Tag, f64, f64, f64)> = extra
        .get::<Fvar>()?
        .map(|f| {
            f.axes
                .iter()
                .map(|a| (a.tag(), a.min_value, a.default_value, a.max_value))
                .collect()
        })
        .unwrap_or_default();
    if base_axes != extra_axes {
        return Err(PatchError::InvalidConfig(format!(
            "Cannot merge fonts with different variable axes: {base_axes:?} != {extra_axes:?}"
        )));
    }

    let base_avar = normalized_avar_segments(base)?;
    let extra_avar = normalized_avar_segments(extra)?;
    if base_avar != extra_avar {
        return Err(PatchError::InvalidConfig(format!(
            "Cannot merge fonts with incompatible avar mappings: {base_avar:?} != {extra_avar:?}"
        )));
    }
    Ok(())
}

fn normalized_avar_segments(font: &mut Font) -> Result<BTreeMap<Tag, Vec<(f64, f64)>>, PatchError> {
    let Some(avar) = font.get::<Avar>()? else {
        return Ok(BTreeMap::new());
    };
    let mut out = BTreeMap::new();
    for (&tag, segs) in &avar.segments {
        if segs.iter().any(|(k, v)| k != v) {
            out.insert(tag, segs.clone());
        }
    }
    Ok(out)
}

fn recalculate_font_metrics(font: &mut Font) -> Result<(), PatchError> {
    if font.has::<Hhea>() && font.has::<Hmtx>() {
        let count = font.get::<Hmtx>()?.map(|h| h.metrics.len() as u32);
        if let Some(mut hhea) = font.get::<Hhea>()?.cloned() {
            if let Some(n) = count {
                hhea.number_of_h_metrics = n;
            }
            hhea.recalc(font)?;
            font.insert(Box::new(hhea));
        }
    }
    if font.has::<Os2>() {
        let widths: Vec<u16> = font
            .get::<Hmtx>()?
            .map(|h| h.metrics.values().map(|&(w, _)| w).collect())
            .unwrap_or_default();
        if let Some(os2) = font.get::<Os2>()? {
            if !widths.is_empty() {
                os2.recalc_avg_char_width(widths);
            }
        }
        recalculate_os2_ranges(font)?;
    }
    Ok(())
}

fn recalculate_os2_ranges(font: &mut Font) -> Result<(), PatchError> {
    if !font.has::<Os2>() {
        return Ok(());
    }
    let unicodes = font
        .require::<Cmap>()?
        .tables
        .iter()
        .filter(|t| t.is_unicode() && !t.is_symbol() && t.format != 14)
        .flat_map(|t| t.cmap.keys().copied())
        .collect();
    let os2 = font.require::<Os2>()?;
    os2.recalc_unicode_ranges(&unicodes, false)?;
    if os2.version >= 1 {
        os2.recalc_code_page_ranges(&unicodes, false)?;
    }
    Ok(())
}
