use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

use fontoxide_ttlib::tables::glyf::{Glyph, Number};
use fontoxide_ttlib::tables::tuple_variation::{Delta, TupleVariation};
use fontoxide_ttlib::tables::{Avar, Cmap, Fvar, Glyf, Gvar, Head, Hhea, Hmtx, Maxp, Os2};
use fontoxide_ttlib::{Font, ReadOptions, Tag, WriteOptions};

use crate::PatchError;
use crate::cjk::merge::{
    CMAP_PREFERENCES, MergeFileResult, MergeResult, allocate_disambiguated_name,
    compatible_hint_programs, merge_cmap_entries, resolve_glyph_additions,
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
    let (mut glyphs_to_add, mut rename_map) =
        resolve_glyph_additions(base, extra, &base_order, &extra_order)?;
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
    let mut entries: Vec<(u32, Glyph, (u16, i16), Vec<TupleVariation>)> =
        Vec::with_capacity(glyphs_to_add.len());

    for (dest_name, source_name) in glyphs_to_add.iter().zip(source_names.iter()) {
        let dest_gid = updated_name_to_gid[dest_name];
        let Some(src_gid) = extra_order.id(source_name) else {
            continue;
        };
        let Some(mut glyph) = extra
            .get::<Glyf>()?
            .and_then(|g| g.glyphs.get(&src_gid).cloned())
        else {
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
                if let Some(&new_gid) = updated_name_to_gid.get(target_name) {
                    comp.glyph = new_gid;
                }
            }
        }
        let metric = extra
            .get::<Hmtx>()?
            .and_then(|h| h.get(src_gid))
            .unwrap_or((0, 0));
        let vars = extra
            .get::<Gvar>()?
            .and_then(|gv| gv.get(src_gid).map(|v| v.to_vec()))
            .unwrap_or_default();
        entries.push((dest_gid, glyph, metric, vars));
    }

    for (dest_gid, glyph, metric, vars) in entries {
        if let Some(base_glyf) = base.get::<Glyf>()? {
            base_glyf.glyphs.insert(dest_gid, glyph);
        }
        if let Some(base_hmtx) = base.get::<Hmtx>()? {
            base_hmtx.set(dest_gid, metric);
        }
        if let Some(base_gvar) = base.get::<Gvar>()? {
            base_gvar.set(dest_gid, vars);
        }
    }

    let glyph_count = updated_order_names.len() as u32;
    base.set_glyph_order(updated_order_names);
    if let Some(maxp) = base.get::<Maxp>()? {
        maxp.num_glyphs = glyph_count;
    }

    let added_codepoints = merge_cmap_entries(
        base,
        extra,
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
    let mut min_master = Font::read(min_bytes.to_vec(), read_opts.clone())?;
    let mut regular_master = Font::read(regular_bytes.to_vec(), read_opts.clone())?;
    let mut max_master = Font::read(max_bytes.to_vec(), read_opts)?;
    let (added_glyphs, added_codepoints) = merge_masters_into_vf_in_memory(
        &mut base,
        &mut min_master,
        &mut regular_master,
        &mut max_master,
        axis_tag,
    )?;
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
    let min_bytes = fs::read(min_path).map_err(|e| {
        PatchError::InvalidConfig(format!("failed to read {}: {e}", min_path.display()))
    })?;
    let reg_bytes = if regular_path == min_path {
        min_bytes.clone()
    } else {
        fs::read(regular_path).map_err(|e| {
            PatchError::InvalidConfig(format!("failed to read {}: {e}", regular_path.display()))
        })?
    };
    let max_bytes = if max_path == min_path {
        min_bytes.clone()
    } else if max_path == regular_path {
        reg_bytes.clone()
    } else {
        fs::read(max_path).map_err(|e| {
            PatchError::InvalidConfig(format!("failed to read {}: {e}", max_path.display()))
        })?
    };

    let mut base = Font::read(base_bytes, read_opts.clone())?;
    let mut min_master = Font::read(min_bytes, read_opts.clone())?;
    let mut regular_master = Font::read(reg_bytes, read_opts.clone())?;
    let mut max_master = Font::read(max_bytes, read_opts)?;
    let (added_glyphs, added_codepoints) = merge_masters_into_vf_in_memory(
        &mut base,
        &mut min_master,
        &mut regular_master,
        &mut max_master,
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

fn merge_masters_into_vf_in_memory(
    base: &mut Font,
    min_master: &mut Font,
    regular_master: &mut Font,
    max_master: &mut Font,
    axis_tag: &str,
) -> Result<(Vec<String>, usize), PatchError> {
    require_table::<Glyf>(base, "Base font", "glyf")?;
    require_table::<Hmtx>(base, "Base font", "hmtx")?;
    require_table::<Gvar>(base, "Base font", "gvar")?;
    require_table::<Cmap>(base, "Base font", "cmap")?;
    require_table::<Maxp>(base, "Base font", "maxp")?;

    let base_upem = base.get::<Head>()?.map(|h| h.units_per_em);
    for (label, master) in [
        ("Min master", &mut *min_master),
        ("Regular master", &mut *regular_master),
        ("Max master", &mut *max_master),
    ] {
        let upem = master.get::<Head>()?.map(|h| h.units_per_em);
        if let (Some(b), Some(m)) = (base_upem, upem)
            && b != m
        {
            return Err(PatchError::InvalidConfig(format!(
                "{label} unitsPerEm mismatch: base={b}, master={m}"
            )));
        }
    }

    let strip_foreign_hints = !compatible_hint_programs(base, regular_master)?;
    let base_order = base.glyph_order()?;
    let reg_order = regular_master.glyph_order()?;
    let min_order = min_master.glyph_order()?;
    let max_order = max_master.glyph_order()?;

    let (mut glyphs_to_add, mut rename_map) =
        resolve_glyph_additions(base, regular_master, &base_order, &reg_order)?;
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

    let reg_h_metrics = regular_master
        .get::<Hmtx>()?
        .map(|h| h.metrics.clone())
        .unwrap_or_default();
    let min_h_metrics = min_master
        .get::<Hmtx>()?
        .map(|h| h.metrics.clone())
        .unwrap_or_default();
    let max_h_metrics = max_master
        .get::<Hmtx>()?
        .map(|h| h.metrics.clone())
        .unwrap_or_default();

    let mut entries: Vec<(u32, Glyph, (u16, i16), Vec<TupleVariation>)> =
        Vec::with_capacity(glyphs_to_add.len());

    for (dest_name, source_name) in glyphs_to_add.iter().zip(source_names.iter()) {
        let dest_gid = updated_name_to_gid[dest_name];
        let Some(reg_gid) = reg_order.id(source_name) else {
            continue;
        };
        let Some(mut glyph) = regular_master
            .get::<Glyf>()?
            .and_then(|g| g.glyphs.get(&reg_gid).cloned())
        else {
            continue;
        };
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
                if let Some(&new_gid) = updated_name_to_gid.get(target_name) {
                    comp.glyph = new_gid;
                }
            }
        }
        let metric = reg_h_metrics.get(&reg_gid).copied().unwrap_or((0, 0));

        let min_gid = min_order.id(source_name).unwrap_or(reg_gid);
        let max_gid = max_order.id(source_name).unwrap_or(reg_gid);
        let reg_coords = regular_master
            .get::<Glyf>()?
            .map(|g| g.coordinates_and_controls(reg_gid, &reg_order, &reg_h_metrics, None))
            .transpose()?
            .map(|(c, _)| c)
            .unwrap_or_default();
        let min_coords = min_master
            .get::<Glyf>()?
            .map(|g| g.coordinates_and_controls(min_gid, &min_order, &min_h_metrics, None))
            .transpose()?
            .map(|(c, _)| c)
            .unwrap_or_default();
        let max_coords = max_master
            .get::<Glyf>()?
            .map(|g| g.coordinates_and_controls(max_gid, &max_order, &max_h_metrics, None))
            .transpose()?
            .map(|(c, _)| c)
            .unwrap_or_default();

        let vars =
            build_weight_variations(&reg_coords, &min_coords, &max_coords, dest_name, axis_tag)?;
        entries.push((dest_gid, glyph, metric, vars));
    }

    for (dest_gid, glyph, metric, vars) in entries {
        if let Some(base_glyf) = base.get::<Glyf>()? {
            base_glyf.glyphs.insert(dest_gid, glyph);
        }
        if let Some(base_hmtx) = base.get::<Hmtx>()? {
            base_hmtx.set(dest_gid, metric);
        }
        if let Some(base_gvar) = base.get::<Gvar>()? {
            base_gvar.set(dest_gid, vars);
        }
    }

    let glyph_count = updated_order_names.len() as u32;
    base.set_glyph_order(updated_order_names);
    if let Some(maxp) = base.get::<Maxp>()? {
        maxp.num_glyphs = glyph_count;
    }

    let added_codepoints = merge_cmap_entries(
        base,
        regular_master,
        &reg_order,
        &updated_name_to_gid,
        &glyphs_to_add,
        &rename_map,
    )?;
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
    let min_delta: Vec<Option<Delta>> = default_coords
        .iter()
        .zip(min_coords.iter())
        .map(|(&(fx, fy), &(tx, ty))| {
            Some(Delta::Point(
                Number::Int((tx - fx + 0.5).floor() as i64),
                Number::Int((ty - fy + 0.5).floor() as i64),
            ))
        })
        .collect();
    let max_delta: Vec<Option<Delta>> = default_coords
        .iter()
        .zip(max_coords.iter())
        .map(|(&(fx, fy), &(tx, ty))| {
            Some(Delta::Point(
                Number::Int((tx - fx + 0.5).floor() as i64),
                Number::Int((ty - fy + 0.5).floor() as i64),
            ))
        })
        .collect();

    let has_nonzero = |deltas: &[Option<Delta>]| {
        deltas.iter().flatten().any(|d| match d {
            Delta::Point(x, y) => x.value() != 0.0 || y.value() != 0.0,
            Delta::Value(v) => v.value() != 0.0,
        })
    };

    let mut variations = Vec::new();
    if has_nonzero(&min_delta) {
        let mut axes = BTreeMap::new();
        axes.insert(axis_tag.to_string(), MIN_WEIGHT_SUPPORT);
        variations.push(TupleVariation {
            axes,
            coordinates: min_delta,
        });
    }
    if has_nonzero(&max_delta) {
        let mut axes = BTreeMap::new();
        axes.insert(axis_tag.to_string(), MAX_WEIGHT_SUPPORT);
        variations.push(TupleVariation {
            axes,
            coordinates: max_delta,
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
        let unicodes: BTreeSet<u32> = font
            .get_best_cmap(&CMAP_PREFERENCES)?
            .map(|m| m.keys().copied().collect())
            .unwrap_or_default();
        let widths: Vec<u16> = font
            .get::<Hmtx>()?
            .map(|h| h.metrics.values().map(|&(w, _)| w).collect())
            .unwrap_or_default();
        if let Some(os2) = font.get::<Os2>()? {
            if !widths.is_empty() {
                os2.recalc_avg_char_width(widths);
            }
            let _ = os2.recalc_unicode_ranges(&unicodes, false)?;
            let _ = os2.recalc_code_page_ranges(&unicodes, false)?;
        }
    }
    Ok(())
}
