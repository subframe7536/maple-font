use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;

use fontoxide_pens::{Transform, TransformPen};
use fontoxide_ttlib::cff::charstring::T2CharString;
use fontoxide_ttlib::pens::T2CharStringPen;
use fontoxide_ttlib::scale_upem::scale_upem;
use fontoxide_ttlib::tables::glyf::{ComponentPlacement, Glyph, Number};
use fontoxide_ttlib::tables::{Cff, Cff2, Cmap, Glyf, Head, Hhea, Hmtx, Os2};
use fontoxide_ttlib::{Font, GlyphOrder, GlyphSet, ReadOptions, Tag, WriteOptions};
use fontoxide_varlib::instancer::{
    AxisLimits, AxisTriple, InstancerOptions, OverlapMode,
    instantiate_variable_font as varlib_instantiate,
};
use fontoxide_varlib::mutator::instantiate_variable_font as mutator_instantiate;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::PatchError;
use crate::cjk::outlines::convert_fonts_to_glyf_in_place;

/// Post-instantiation source master transform matching `scripts/cjk/instances.py`:
/// 1. `apply_source_master_transform`
/// 2. `normalize_widths`
/// 3. optional `convert_cff_static_to_glyf`
/// 4. `recalculate_font`
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct SourceMasterTransform {
    pub target_advance_width: u16,
    pub x_scale: f64,
    pub y_scale: f64,
    pub x_shift: i64,
    pub y_shift: i64,
    /// Convert a static `CFF ` table to TrueType `glyf` outlines after transforming.
    pub convert_cff_to_glyf: bool,
    /// Additional Unicode codepoints treated as zero-width combining marks (`Mn`).
    /// `0x0300..=0x036F` and `.notdef` are always treated as zero-width.
    pub zero_width_codepoints: Vec<u32>,
}

impl Default for SourceMasterTransform {
    fn default() -> Self {
        Self {
            target_advance_width: 1200,
            x_scale: 1.0,
            y_scale: 1.0,
            x_shift: 0,
            y_shift: 0,
            convert_cff_to_glyf: true,
            zero_width_codepoints: Vec::new(),
        }
    }
}

/// Specification for instantiating a variable font into a static or partial instance.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct InstanceSpec {
    /// Axis user coordinates to pin (e.g. `{"wght": 400.0}`).
    pub axes: BTreeMap<String, f64>,
    /// Perform IUP optimization on remaining `gvar` deltas.
    pub optimize: bool,
    /// Pin any unmentioned axes to their defaults to emit a static font.
    pub make_static: bool,
    /// Update `name` table and style bits from `STAT` axis values.
    pub update_font_names: bool,
    /// Downgrade `CFF2` to `CFF ` for a full static instance.
    pub downgrade_cff2: bool,
    /// Remove overlaps during instancing (uses `linesweeper`).
    pub remove_overlaps: bool,
    /// Optional target `head.unitsPerEm` scaling applied after instancing.
    pub target_upem: Option<u16>,
    /// Optional table tags (4 ASCII chars each) to drop after instancing.
    pub drop_tables: Vec<String>,
    /// Optional fused CJK source-master transform pipeline.
    pub transform: Option<SourceMasterTransform>,
}

impl Default for InstanceSpec {
    fn default() -> Self {
        Self {
            axes: BTreeMap::new(),
            optimize: true,
            make_static: true,
            update_font_names: false,
            downgrade_cff2: false,
            remove_overlaps: false,
            target_upem: None,
            drop_tables: Vec::new(),
            transform: None,
        }
    }
}

/// Instantiate a variable font from raw bytes according to `spec`.
pub fn instantiate_variable_font(
    font_bytes: &[u8],
    spec: &InstanceSpec,
) -> Result<Vec<u8>, PatchError> {
    let shared: Arc<[u8]> = Arc::from(font_bytes.to_vec());
    instantiate_from_arc(shared, spec)
}

/// Instantiate multiple specs from the same variable font in parallel via `rayon`.
pub fn instantiate_variable_font_batch(
    font_bytes: &[u8],
    specs: &[InstanceSpec],
) -> Result<Vec<Vec<u8>>, PatchError> {
    let shared: Arc<[u8]> = Arc::from(font_bytes.to_vec());
    specs
        .par_iter()
        .map(|spec| instantiate_from_arc(Arc::clone(&shared), spec))
        .collect()
}

// Atomic writes replace the final directory entry. Resolve links in the parent
// path, including before '..', but leave the output filename itself intact.
fn output_destination(path: &Path) -> std::io::Result<PathBuf> {
    let absolute = std::path::absolute(path)?;
    let name = absolute.file_name().ok_or_else(|| {
        std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "expected an output filename",
        )
    })?;
    let mut parent = PathBuf::new();
    for component in absolute.parent().unwrap().components() {
        match component {
            Component::ParentDir => {
                parent.pop();
            }
            Component::Normal(part) => {
                parent.push(part);
                match fs::canonicalize(&parent) {
                    Ok(real) => parent = real,
                    // The writer creates missing directories after validation.
                    Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
                    Err(err) => return Err(err),
                }
            }
            other => parent.push(other),
        }
    }
    Ok(parent.join(name))
}

fn validate_output_paths(paths: &[PathBuf]) -> Result<(), PatchError> {
    let mut seen = BTreeSet::new();
    for path in paths {
        let destination = output_destination(path).map_err(|err| {
            PatchError::InvalidConfig(format!(
                "cannot resolve output path {}: {err}",
                path.display()
            ))
        })?;
        if !seen.insert(destination) {
            return Err(PatchError::InvalidConfig(format!(
                "duplicate output path: {}",
                path.display()
            )));
        }
    }
    Ok(())
}

/// Read `input_path` once, instantiate every spec in parallel via `rayon`,
/// and write each output atomically to disk from Rust.
pub fn instantiate_variable_font_batch_to_files(
    input_path: &Path,
    specs: &[InstanceSpec],
    output_paths: &[PathBuf],
) -> Result<(), PatchError> {
    if specs.len() != output_paths.len() {
        return Err(PatchError::InvalidConfig(format!(
            "specs ({}) and output_paths ({}) length mismatch",
            specs.len(),
            output_paths.len()
        )));
    }
    if specs.is_empty() {
        return Ok(());
    }
    validate_output_paths(output_paths)?;
    let raw = fs::read(input_path).map_err(|e| {
        PatchError::InvalidConfig(format!("failed to read {}: {e}", input_path.display()))
    })?;
    let shared: Arc<[u8]> = Arc::from(raw);
    specs
        .par_iter()
        .zip(output_paths.par_iter())
        .try_for_each(|(spec, output_path)| {
            let bytes = instantiate_from_arc(Arc::clone(&shared), spec)?;
            crate::cjk::write_bytes_atomic(output_path, &bytes)
        })
}

/// Read a CFF2 variable font once, instantiate all requested masters in parallel
/// via `fontoxide_varlib::mutator` (preserving exact unspecialized charstring
/// topology across masters), convert all masters jointly to `glyf` in memory via
/// `Cu2QuMultiPen`, optionally transform, and save each `.ttf` atomically.
pub fn instantiate_cff2_masters_to_glyf_files(
    input_path: &Path,
    master_axes: &[BTreeMap<String, f64>],
    output_paths: &[PathBuf],
    target_upem: Option<u16>,
    transform: Option<&SourceMasterTransform>,
) -> Result<(), PatchError> {
    if master_axes.len() != output_paths.len() {
        return Err(PatchError::InvalidConfig(format!(
            "master_axes ({}) and output_paths ({}) length mismatch",
            master_axes.len(),
            output_paths.len()
        )));
    }
    if master_axes.is_empty() {
        return Ok(());
    }
    validate_output_paths(output_paths)?;
    let raw = fs::read(input_path).map_err(|e| {
        PatchError::InvalidConfig(format!("failed to read {}: {e}", input_path.display()))
    })?;
    let shared: Arc<[u8]> = Arc::from(raw);

    let mut fonts: Vec<Font> = master_axes
        .par_iter()
        .map(|axes| {
            let mut read_opts = ReadOptions::default();
            read_opts.recalc_timestamp = false;
            let mut font = Font::read(Arc::clone(&shared), read_opts)?;
            let location: Vec<(String, f64)> =
                axes.iter().map(|(tag, &val)| (tag.clone(), val)).collect();
            mutator_instantiate(&mut font, &location, true)
                .map_err(|e| PatchError::InvalidConfig(format!("mutator failed: {e}")))?;
            if let Some(upem) = target_upem {
                let current_upem = font.get::<Head>()?.map(|h| h.units_per_em);
                if current_upem != Some(upem) {
                    scale_upem(&mut font, upem)?;
                }
            }
            Ok(font)
        })
        .collect::<Result<Vec<_>, PatchError>>()?;

    convert_fonts_to_glyf_in_place(&mut fonts)?;

    fonts
        .par_iter_mut()
        .zip(output_paths.par_iter())
        .try_for_each(|(font, output_path)| {
            if let Some(t) = transform {
                apply_source_master_pipeline(font, t)?;
            }
            let bytes = font.write(&WriteOptions::default())?;
            crate::cjk::write_bytes_atomic(output_path, &bytes)
        })
}

fn instantiate_from_arc(data: Arc<[u8]>, spec: &InstanceSpec) -> Result<Vec<u8>, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut font = Font::read(data, read_opts)?;

    let limits: AxisLimits = spec
        .axes
        .iter()
        .map(|(tag, &value)| (tag.clone(), Some(AxisTriple::pin(value))))
        .collect();
    let options = InstancerOptions {
        optimize: spec.optimize,
        // Always defer overlap removal to `super::overlaps::remove_overlaps_in_place`
        // so simple glyphs run in parallel across rayon workers and stale flags clear.
        overlap: OverlapMode::KeepAndSetFlags,
        make_static: spec.make_static,
        update_font_names: spec.update_font_names,
        downgrade_cff2: spec.downgrade_cff2,
    };

    varlib_instantiate(&mut font, &limits, &options)
        .map_err(|e| PatchError::InvalidConfig(format!("instancer failed: {e}")))?;

    if spec.transform.is_some()
        && (font.contains(Tag::new(b"fvar")) || font.contains(Tag::new(b"gvar")))
    {
        return Err(PatchError::InvalidConfig(
            "source master transforms require a fully instantiated static font".into(),
        ));
    }

    if let Some(target_upem) = spec.target_upem {
        let current_upem = font.get::<Head>()?.map(|h| h.units_per_em);
        if current_upem != Some(target_upem) {
            scale_upem(&mut font, target_upem)?;
        }
    }

    for tag_str in &spec.drop_tables {
        let bytes: [u8; 4] = tag_str.as_bytes().try_into().map_err(|_| {
            PatchError::InvalidConfig(format!("drop_tables tag must be 4 ASCII bytes: {tag_str}"))
        })?;
        font.remove(Tag::new(&bytes));
    }

    if let Some(transform) = &spec.transform {
        apply_source_master_pipeline(&mut font, transform)?;
    }

    if spec.remove_overlaps {
        super::overlaps::remove_overlaps_in_place(&mut font, None, true, false)?;
    }

    Ok(font.write(&WriteOptions::default())?)
}

fn apply_source_master_pipeline(
    font: &mut Font,
    transform: &SourceMasterTransform,
) -> Result<(), PatchError> {
    let order: GlyphOrder = (*font.glyph_order()?).clone();
    let zero_width_gids = collect_zero_width_gids(font, &order, &transform.zero_width_codepoints)?;

    apply_source_master_transform(font, &order, &zero_width_gids, transform)?;
    normalize_widths(
        font,
        &order,
        &zero_width_gids,
        transform.target_advance_width,
    )?;
    if transform.convert_cff_to_glyf && font.contains(Tag::new(b"CFF ")) {
        convert_fonts_to_glyf_in_place(std::slice::from_mut(font))?;
    }
    recalculate_font(font, transform.target_advance_width)?;
    Ok(())
}

fn collect_unicode_cmap(font: &mut Font) -> Result<BTreeMap<u32, u32>, PatchError> {
    let mut map = BTreeMap::new();
    if let Some(cmap) = font.get::<Cmap>()? {
        for subtable in &cmap.tables {
            if subtable.is_unicode() {
                for (&cp, &gid) in subtable.cmap.iter() {
                    map.insert(cp, gid);
                }
            }
        }
    }
    Ok(map)
}

fn collect_zero_width_gids(
    font: &mut Font,
    order: &GlyphOrder,
    extra_codepoints: &[u32],
) -> Result<BTreeSet<u32>, PatchError> {
    let extra: BTreeSet<u32> = extra_codepoints.iter().copied().collect();
    let mut zero_width = BTreeSet::new();
    if let Some(notdef) = order.id(".notdef") {
        zero_width.insert(notdef);
    }
    for (cp, gid) in collect_unicode_cmap(font)? {
        if (0x0300..=0x036F).contains(&cp) || extra.contains(&cp) {
            zero_width.insert(gid);
        }
    }
    Ok(zero_width)
}

fn apply_source_master_transform(
    font: &mut Font,
    order: &GlyphOrder,
    zero_width_gids: &BTreeSet<u32>,
    transform: &SourceMasterTransform,
) -> Result<(), PatchError> {
    let num_glyphs = order.names().len() as u32;
    let metrics_snapshot: BTreeMap<u32, (u16, i16)> = font
        .get::<Hmtx>()?
        .map(|h| h.metrics.clone())
        .unwrap_or_default();

    let target_gids: BTreeSet<u32> = (0..num_glyphs)
        .filter(|gid| metrics_snapshot.contains_key(gid) && !zero_width_gids.contains(gid))
        .collect();

    let has_cff2 = font.contains(Tag::new(b"CFF2"));
    let has_cff = font.contains(Tag::new(b"CFF "));
    if has_cff2 || has_cff {
        transform_cff_source_glyphs(font, order, &target_gids, transform, has_cff2)?;
        if transform.x_scale != 1.0 || transform.x_shift != 0 {
            if let Some(hmtx) = font.get::<Hmtx>()? {
                for gid in &target_gids {
                    if let Some(&(advance, lsb)) = metrics_snapshot.get(gid) {
                        let new_lsb = (lsb as f64 * transform.x_scale).round_ties_even() as i16
                            + transform.x_shift as i16;
                        hmtx.set(*gid, (advance, new_lsb));
                    }
                }
            }
        }
        return Ok(());
    }

    let Some(glyf) = font.get::<Glyf>()? else {
        return Ok(());
    };
    // Snapshot unsafe components before transforming their children. A matrix
    // would otherwise scale the global shift, and a zero-width child would
    // miss the parent scale. Keep simple translations as composites.
    if transform.x_shift != 0
        || transform.y_shift != 0
        || transform.x_scale != 1.0
        || transform.y_scale != 1.0
    {
        let mut flattened = Vec::new();
        for (&gid, glyph) in &glyf.glyphs {
            let selected = target_gids.contains(&gid);
            if glyph.components.iter().any(|comp| {
                selected != target_gids.contains(&comp.glyph)
                    || (selected
                        && (comp.transform.is_some()
                            || !matches!(comp.placement, ComponentPlacement::Offset { .. })))
            }) {
                let (mut coordinates, end_pts_of_contours, flags) =
                    glyf.coordinates(gid, order, false)?;
                if !selected {
                    // Selected coordinates are rounded after the full transform.
                    for (x, y) in &mut coordinates {
                        *x = (*x + 0.5).floor();
                        *y = (*y + 0.5).floor();
                    }
                }
                let mut outline = Glyph {
                    number_of_contours: end_pts_of_contours.len() as i64,
                    coordinates,
                    end_pts_of_contours,
                    flags,
                    ..Glyph::default()
                };
                crate::cjk::clear_glyph_program(&mut outline);
                flattened.push((gid, outline));
            }
        }
        for (gid, outline) in flattened {
            glyf.glyphs.insert(gid, outline);
            glyf.recalc_glyph_bounds(gid, order)?;
        }
    }
    let mut composites = Vec::new();
    for &gid in &target_gids {
        let Some(glyph) = glyf.glyphs.get_mut(&gid) else {
            continue;
        };
        if glyph.is_composite() {
            composites.push(gid);
            for comp in &mut glyph.components {
                if let ComponentPlacement::Offset { x, y } = &mut comp.placement {
                    *x = Number::Int((x.value() * transform.x_scale).round_ties_even() as i64);
                    *y = Number::Int((y.value() * transform.y_scale).round_ties_even() as i64);
                }
            }
            crate::cjk::clear_glyph_program(glyph);
            glyph.data = None;
        } else if glyph.number_of_contours > 0 {
            for (x, y) in &mut glyph.coordinates {
                // Match fontTools `GlyphCoordinates.toInt()` (`otRound`: floor(v + 0.5)).
                *x = (*x * transform.x_scale + transform.x_shift as f64 + 0.5).floor();
                *y = (*y * transform.y_scale + transform.y_shift as f64 + 0.5).floor();
            }
            crate::cjk::clear_glyph_program(glyph);
            glyph.data = None;
        }
        if !glyph.is_composite() {
            glyf.recalc_glyph_bounds(gid, order)?;
        }
    }
    for &gid in &composites {
        glyf.recalc_glyph_bounds(gid, order)?;
    }
    let mut updated_lsbs = Vec::new();
    for &gid in &target_gids {
        if let Some(glyph) = glyf.glyphs.get(&gid)
            && glyph.number_of_contours != 0
        {
            updated_lsbs.push((gid, glyph.x_min as i16));
        }
    }
    if !updated_lsbs.is_empty()
        && let Some(hmtx) = font.get::<Hmtx>()?
    {
        for (gid, new_lsb) in updated_lsbs {
            if let Some(&(advance, _)) = metrics_snapshot.get(&gid) {
                hmtx.set(gid, (advance, new_lsb));
            }
        }
    }
    Ok(())
}

fn transform_cff_source_glyphs(
    font: &mut Font,
    order: &GlyphOrder,
    target_gids: &BTreeSet<u32>,
    transform: &SourceMasterTransform,
    is_cff2: bool,
) -> Result<(), PatchError> {
    let affine = Transform::new(
        transform.x_scale,
        0.0,
        0.0,
        transform.y_scale,
        transform.x_shift as f64,
        transform.y_shift as f64,
    );

    let mut rebuilt: Vec<(String, T2CharString)> = Vec::with_capacity(target_gids.len());
    {
        let glyph_set = GlyphSet::new(font)?;
        for &gid in target_gids {
            let name = order.name(gid);
            let mut t2_pen = T2CharStringPen::new(None, None, 0.5, is_cff2)?;
            let mut tp = TransformPen::new(&mut t2_pen, affine);
            glyph_set.draw(&name, &mut tp)?;
            rebuilt.push((name.into_owned(), t2_pen.get_char_string(true)?));
        }
    }

    let cff = if is_cff2 {
        font.get::<Cff2>()?.map(|t| &mut t.cff)
    } else {
        font.get::<Cff>()?.map(|t| &mut t.cff)
    };
    let Some(cff) = cff else {
        return Ok(());
    };
    let Some(top_dict) = cff.top_dicts.first_mut() else {
        return Ok(());
    };
    let Some(char_strings) = top_dict.char_strings.as_mut() else {
        return Ok(());
    };
    for (name, cs) in rebuilt {
        if let Some(idx) = char_strings.index(&name) {
            char_strings.items[idx] = cs;
        }
    }
    Ok(())
}

fn normalize_widths(
    font: &mut Font,
    order: &GlyphOrder,
    zero_width_gids: &BTreeSet<u32>,
    target_advance_width: u16,
) -> Result<(), PatchError> {
    let num_glyphs = order.names().len() as u32;
    if let Some(hmtx) = font.get::<Hmtx>()? {
        for gid in 0..num_glyphs {
            if let Some((_, lsb)) = hmtx.get(gid) {
                let width = if zero_width_gids.contains(&gid) {
                    0
                } else {
                    target_advance_width
                };
                hmtx.set(gid, (width, lsb));
            }
        }
    }
    if let Some(hhea) = font.get::<Hhea>()? {
        hhea.advance_width_max = target_advance_width;
    }
    font.remove(Tag::new(b"HVAR"));
    Ok(())
}

fn recalculate_font(font: &mut Font, target_advance_width: u16) -> Result<(), PatchError> {
    let num_hmetrics = font
        .get::<Hmtx>()?
        .map(|h| h.metrics.len() as u32)
        .unwrap_or(0);
    if let Some(mut hhea) = font.get::<Hhea>()?.cloned() {
        hhea.number_of_h_metrics = num_hmetrics;
        hhea.recalc(font)?;
        font.insert(Box::new(hhea));
    }

    let unicodes: BTreeSet<u32> = collect_unicode_cmap(font)?.into_keys().collect();
    if let Some(os2) = font.get::<Os2>()? {
        os2.recalc_unicode_ranges(&unicodes, false)?;
        if os2.version >= 1 {
            os2.recalc_code_page_ranges(&unicodes, false)?;
        }
        os2.x_avg_char_width = (target_advance_width / 2) as i16;
    }
    Ok(())
}
