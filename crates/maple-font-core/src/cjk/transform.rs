use std::collections::{BTreeMap, BTreeSet};

use fontoxide_ttlib::tables::glyf::{ComponentPlacement, Glyph, Number};
use fontoxide_ttlib::tables::{Cmap, Fpgm, Glyf, Gvar, Hhea, Hmtx};
use fontoxide_ttlib::{Font, GlyphOrder, ReadOptions, WriteOptions};
use serde::{Deserialize, Serialize};

use crate::PatchError;
use crate::cjk::merge::CMAP_PREFERENCES;

const FULLWIDTH_PUNCTUATION_RANGES: [(u32, u32); 9] = [
    (0x3000, 0x303F), // CJK Symbols and Punctuation
    (0xFF01, 0xFF0F), // Fullwidth ASCII Punctuation (! to /)
    (0xFF1A, 0xFF20), // Fullwidth ASCII Punctuation (: to @)
    (0xFF3B, 0xFF40), // Fullwidth ASCII Punctuation ([ to `)
    (0xFF5B, 0xFF60), // Fullwidth ASCII Punctuation ({ to ｠)
    (0x2014, 0x2014), // Em Dash
    (0x2018, 0x2019), // Single Quotes
    (0x201C, 0x201D), // Double Quotes
    (0x2026, 0x2026), // Horizontal Ellipsis
];

const FALLBACK_FULLWIDTH_PUNCTUATION_GLYPHS: [&str; 13] = [
    "ellipsis.full",
    "emdash.full",
    "quotedblleft.full",
    "quotedblright.full",
    "quoteleft.full",
    "quoteright.full",
    "uni3001.tw",
    "uni3002.tw",
    "uniFF01.tw",
    "uniFF0C.tw",
    "uniFF1A.tw",
    "uniFF1B.tw",
    "uniFF1F.tw",
];

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct CjkTransformConfig {
    pub match_width: u16,
    pub target_width: u16,
    pub scale_factor: (f64, f64),
    pub scale_punctuation_factor: Option<(f64, f64)>,
    pub special_names: Vec<String>,
    pub glyph_target_widths: BTreeMap<String, u16>,
}

impl Default for CjkTransformConfig {
    fn default() -> Self {
        Self {
            match_width: 1000,
            target_width: 1200,
            scale_factor: (1.0, 1.0),
            scale_punctuation_factor: None,
            special_names: Vec::new(),
            glyph_target_widths: BTreeMap::new(),
        }
    }
}

/// Transform a static TrueType font. Instantiate variable fonts before calling this function.
pub fn change_glyph_width_or_scale(
    font_bytes: &[u8],
    config: &CjkTransformConfig,
) -> Result<Vec<u8>, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut font = Font::read(font_bytes.to_vec(), read_opts)?;
    apply_glyph_width_or_scale_in_place(&mut font, config)?;
    Ok(font.write(&WriteOptions::default())?)
}

pub(crate) fn apply_glyph_width_or_scale_in_place(
    font: &mut Font,
    config: &CjkTransformConfig,
) -> Result<(), PatchError> {
    if !font.has::<Glyf>() || !font.has::<Hmtx>() {
        return Err(PatchError::InvalidConfig(
            "change_glyph_width_or_scale requires glyf and hmtx tables".into(),
        ));
    }

    if font.has::<Gvar>() {
        return Err(PatchError::InvalidConfig(
            "instantiate the variable font before applying CJK width transforms".into(),
        ));
    }
    let punctuation_factor = config
        .scale_punctuation_factor
        .unwrap_or(config.scale_factor);
    let use_separate_punctuation_scale = punctuation_factor != config.scale_factor;
    let order: GlyphOrder = (*font.glyph_order()?).clone();
    let punctuation_gids = if use_separate_punctuation_scale {
        collect_fullwidth_punctuation_gids(font, &order)?
    } else {
        BTreeSet::new()
    };

    let special_names: BTreeSet<&str> = config.special_names.iter().map(String::as_str).collect();
    let special_gids: BTreeSet<u32> = order
        .names()
        .iter()
        .enumerate()
        .filter(|(_, n)| special_names.contains(n.as_str()))
        .map(|(i, _)| i as u32)
        .collect();

    let metrics_snapshot: BTreeMap<u32, (u16, i16)> = font
        .get::<Hmtx>()?
        .map(|h| h.metrics.clone())
        .unwrap_or_default();

    let has_special_quote_translation = special_gids.iter().any(|gid| {
        let name = order.name(*gid);
        metrics_snapshot
            .get(gid)
            .is_some_and(|&(w, _)| w == config.match_width)
            && special_cjk_translate_x(&name, config.target_width) != 0.0
    });

    let mut modified_gids: BTreeSet<u32> = BTreeSet::new();
    let needs_decompose = use_separate_punctuation_scale
        || !config.glyph_target_widths.is_empty()
        || config.scale_factor != (1.0, 1.0)
        || config.target_width != config.match_width
        || has_special_quote_translation;

    if needs_decompose {
        reject_non_identity_transform_on_composite_hinted_font(font, &order)?;
        let to_decompose = find_mismatched_cjk_composites(
            font,
            &order,
            &metrics_snapshot,
            config,
            punctuation_factor,
            &punctuation_gids,
            &special_gids,
        )?;
        if !to_decompose.is_empty() {
            let glyf = font.require::<Glyf>()?;
            // Snapshot all outlines before editing their shared components. Work in
            // glyf coordinates: drawing through a glyph set can apply LSB offsets.
            let mut decomposed = Vec::with_capacity(to_decompose.len());
            for gid in to_decompose {
                let (mut coordinates, end_pts_of_contours, flags) =
                    glyf.coordinates(gid, &order, false)?;
                for (x, y) in &mut coordinates {
                    *x = (*x + 0.5).floor();
                    *y = (*y + 0.5).floor();
                }
                let mut glyph = Glyph {
                    number_of_contours: end_pts_of_contours.len() as i64,
                    coordinates,
                    end_pts_of_contours,
                    flags,
                    ..Glyph::default()
                };
                crate::cjk::clear_glyph_program(&mut glyph);
                decomposed.push((gid, glyph));
            }
            for (gid, glyph) in decomposed {
                glyf.glyphs.insert(gid, glyph);
                glyf.recalc_glyph_bounds(gid, &order)?;
            }
        }
    }

    let num_glyphs = order.names().len() as u32;
    let mut shifted = vec![false; num_glyphs as usize];
    for &gid in font.require::<Glyf>()?.glyphs.keys() {
        if let Some(flag) = shifted.get_mut(gid as usize) {
            *flag = !special_gids.contains(&gid)
                && metrics_snapshot
                    .get(&gid)
                    .is_some_and(|&(w, _)| w == config.match_width);
        }
    }
    for gid in 0..num_glyphs {
        let name = order.name(gid);
        let active_target_width = config
            .glyph_target_widths
            .get(name.as_ref())
            .copied()
            .unwrap_or(config.target_width);
        let Some(&(width, lsb)) = metrics_snapshot.get(&gid) else {
            continue;
        };

        if special_gids.contains(&gid) {
            let factor = active_target_width as f64 / config.match_width as f64;
            if width == 0 {
                if factor != 1.0
                    && transform_glyph_geometry(
                        font,
                        &order,
                        gid,
                        (factor, 1.0),
                        0.0,
                        0.0,
                        0,
                        lsb,
                        false,
                    )?
                {
                    modified_gids.insert(gid);
                }
                continue;
            }
            if width != config.match_width {
                continue;
            }
            let tx = special_cjk_translate_x(&name, active_target_width);
            if factor == 1.0 && tx == 0.0 && active_target_width == width {
                continue;
            }
            // Match Python `_change_special_cjk_glyph(..., apply_thicken=False)` (#914).
            let thicken_strength = 0.0;
            if transform_glyph_geometry(
                font,
                &order,
                gid,
                (factor, 1.0),
                tx,
                thicken_strength,
                active_target_width,
                lsb,
                true,
            )? {
                modified_gids.insert(gid);
            }
            continue;
        }

        let active_scale = if punctuation_gids.contains(&gid) {
            punctuation_factor
        } else {
            config.scale_factor
        };

        if width == 0 {
            if active_scale != (1.0, 1.0)
                && transform_glyph_geometry(
                    font,
                    &order,
                    gid,
                    active_scale,
                    0.0,
                    0.0,
                    0,
                    lsb,
                    false,
                )?
            {
                modified_gids.insert(gid);
            }
            continue;
        }
        if width != config.match_width {
            continue;
        }

        let is_empty = font
            .get::<Glyf>()?
            .and_then(|g| g.glyphs.get(&gid))
            .is_none_or(|g| g.number_of_contours == 0);
        if is_empty {
            if let Some(hmtx) = font.get::<Hmtx>()? {
                hmtx.set(gid, (active_target_width, lsb));
            }
            continue;
        }

        let delta =
            (active_target_width as f64 - (width as f64 * active_scale.0).round_ties_even()) / 2.0;
        if active_scale == (1.0, 1.0) && delta == 0.0 {
            continue;
        }

        let is_composite = font
            .get::<Glyf>()?
            .and_then(|g| g.glyphs.get(&gid))
            .is_some_and(Glyph::is_composite);

        if is_composite {
            if let Some(glyf) = font.get::<Glyf>()?
                && let Some(glyph) = glyf.glyphs.get_mut(&gid)
            {
                for comp in &mut glyph.components {
                    let comp_delta = if shifted.get(comp.glyph as usize).copied().unwrap_or(false) {
                        0.0
                    } else {
                        delta
                    };
                    if let ComponentPlacement::Offset { x, y } = &mut comp.placement {
                        *x = Number::Int(
                            (x.value() * active_scale.0 + comp_delta).round_ties_even() as i64,
                        );
                        *y = Number::Int((y.value() * active_scale.1).round_ties_even() as i64);
                    }
                }
                crate::cjk::clear_glyph_program(glyph);
                glyph.data = None;
            }
            if let Some(hmtx) = font.get::<Hmtx>()? {
                hmtx.set(gid, (active_target_width, lsb));
            }
            modified_gids.insert(gid);
        } else if transform_simple_glyph(
            font,
            gid,
            active_scale,
            delta,
            0.0,
            active_target_width,
            lsb,
        )? {
            modified_gids.insert(gid);
        }
    }

    recalculate_composite_metrics(font, &order, &modified_gids)?;

    // Update `hhea.advance_width_max`.
    let max_width = font
        .get::<Hmtx>()?
        .and_then(|h| h.metrics.values().map(|&(w, _)| w).max());
    if let Some(max_w) = max_width
        && let Some(hhea) = font.get::<Hhea>()?
    {
        hhea.advance_width_max = max_w;
    }

    Ok(())
}

fn reject_non_identity_transform_on_composite_hinted_font(
    font: &mut Font,
    order: &GlyphOrder,
) -> Result<(), PatchError> {
    if !font.has::<Glyf>() || !font.has::<Fpgm>() {
        return Ok(());
    }
    if order.names().iter().any(|n| n == ".ttfautohint") {
        return Err(PatchError::InvalidConfig(
            "Cannot apply non-identity geometry transforms to a font with \
             ttfautohint composite hinting (.ttfautohint present)"
                .into(),
        ));
    }
    let has_bookkeeping = font.get::<Glyf>()?.is_some_and(|glyf| {
        glyf.glyphs.values().any(|glyph| {
            if glyph.number_of_contours != 1 || glyph.coordinates.len() != 1 {
                return false;
            }
            let Some(program) = &glyph.program else {
                return false;
            };
            let bc = &program.bytecode;
            bc.len() == 7
                && bc[0] == 0xB2
                && bc[2] == 0x64
                && bc[1] == bc[3]
                && &bc[4..] == b"\x45\x60\x44"
                && glyph.coordinates[0] == (0.0, 0.0)
        })
    });
    if has_bookkeeping {
        return Err(PatchError::InvalidConfig(
            "Cannot apply non-identity geometry transforms to a font with \
             ttfautohint composite hinting (.ttfautohint bytecode present)"
                .into(),
        ));
    }
    Ok(())
}

fn recalculate_composite_metrics(
    font: &mut Font,
    order: &GlyphOrder,
    modified_gids: &BTreeSet<u32>,
) -> Result<(), PatchError> {
    if modified_gids.is_empty() {
        return Ok(());
    }
    let Some(glyf) = font.get::<Glyf>()? else {
        return Ok(());
    };
    let mut parents: BTreeMap<u32, Vec<u32>> = BTreeMap::new();
    for (&gid, glyph) in &glyf.glyphs {
        if glyph.is_composite() {
            for comp in &glyph.components {
                parents.entry(comp.glyph).or_default().push(gid);
            }
        }
    }
    let mut affected_composites: BTreeSet<u32> = modified_gids
        .iter()
        .copied()
        .filter(|gid| glyf.glyphs.get(gid).is_some_and(Glyph::is_composite))
        .collect();
    let mut stack: Vec<u32> = modified_gids.iter().copied().collect();
    while let Some(gid) = stack.pop() {
        if let Some(parent_list) = parents.get(&gid) {
            for &parent in parent_list {
                if affected_composites.insert(parent) {
                    stack.push(parent);
                }
            }
        }
    }

    let mut updated_lsbs: Vec<(u32, i16)> = Vec::new();
    for gid in affected_composites {
        if let Some(glyph) = glyf.glyphs.get_mut(&gid) {
            crate::cjk::clear_glyph_program(glyph);
            glyph.data = None;
        }
        glyf.recalc_glyph_bounds(gid, order)?;
        let x_min = glyf.glyphs.get(&gid).map(|g| g.x_min as i16).unwrap_or(0);
        updated_lsbs.push((gid, x_min));
    }
    if !updated_lsbs.is_empty()
        && let Some(hmtx) = font.get::<Hmtx>()?
    {
        for (gid, x_min) in updated_lsbs {
            if let Some((w, _)) = hmtx.get(gid) {
                hmtx.set(gid, (w, x_min));
            }
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn transform_glyph_geometry(
    font: &mut Font,
    order: &GlyphOrder,
    gid: u32,
    scale: (f64, f64),
    translate_x: f64,
    thicken_strength: f64,
    target_width: u16,
    fallback_lsb: i16,
    scale_empty_lsb: bool,
) -> Result<bool, PatchError> {
    let glyph_kind = font.get::<Glyf>()?.and_then(|g| {
        g.glyphs.get(&gid).map(|glyph| {
            if glyph.is_composite() {
                1u8
            } else if glyph.number_of_contours == 0 {
                0u8
            } else {
                2u8
            }
        })
    });
    match glyph_kind {
        None => Ok(false),
        Some(0) => {
            let new_lsb = if scale_empty_lsb {
                (fallback_lsb as f64 * scale.0).round_ties_even() as i16
            } else {
                0
            };
            if let Some(hmtx) = font.get::<Hmtx>()? {
                hmtx.set(gid, (target_width, new_lsb));
            }
            Ok(true)
        }
        Some(1) => {
            let mut new_lsb = fallback_lsb;
            if let Some(glyf) = font.get::<Glyf>()? {
                if let Some(glyph) = glyf.glyphs.get_mut(&gid) {
                    for comp in &mut glyph.components {
                        if let ComponentPlacement::Offset { x, y } = &mut comp.placement {
                            *x = Number::Int((x.value() * scale.0).round_ties_even() as i64);
                            *y = Number::Int((y.value() * scale.1).round_ties_even() as i64);
                        }
                    }
                    crate::cjk::clear_glyph_program(glyph);
                    glyph.data = None;
                }
                glyf.recalc_glyph_bounds(gid, order)?;
                new_lsb = glyf
                    .glyphs
                    .get(&gid)
                    .map(|g| g.x_min as i16)
                    .unwrap_or(fallback_lsb);
            }
            if let Some(hmtx) = font.get::<Hmtx>()? {
                hmtx.set(gid, (target_width, new_lsb));
            }
            Ok(true)
        }
        Some(_) => transform_simple_glyph(
            font,
            gid,
            scale,
            translate_x,
            thicken_strength,
            target_width,
            fallback_lsb,
        ),
    }
}

fn calculate_miter_normal(prev: (f64, f64), curr: (f64, f64), next: (f64, f64)) -> (f64, f64) {
    let dx_in = curr.0 - prev.0;
    let dy_in = curr.1 - prev.1;
    let dx_out = next.0 - curr.0;
    let dy_out = next.1 - curr.1;
    let vx = (-dy_in - dy_out) / 2.0;
    let vy = (dx_in + dx_out) / 2.0;
    let length = vx.hypot(vy);
    if length > 0.0 {
        (vx / length, vy / length)
    } else {
        (0.0, 0.0)
    }
}

fn apply_smart_thicken(coords: &[(f64, f64)], strength: f64) -> Vec<(f64, f64)> {
    let n = coords.len();
    if n < 3 {
        return coords.to_vec();
    }
    let (mut x_min, mut x_max) = (f64::INFINITY, f64::NEG_INFINITY);
    let (mut y_min, mut y_max) = (f64::INFINITY, f64::NEG_INFINITY);
    for &(x, y) in coords {
        x_min = x_min.min(x);
        x_max = x_max.max(x);
        y_min = y_min.min(y);
        y_max = y_max.max(y);
    }
    let width = x_max - x_min;
    let height = y_max - y_min;
    if width == 0.0 || height == 0.0 {
        return coords.to_vec();
    }
    let max_expansion = width.min(height) * 0.3 * strength.abs();
    let center_x = (x_min + x_max) / 2.0;
    let center_y = (y_min + y_max) / 2.0;
    let pad_x = width * 0.1;
    let pad_y = height * 0.1;
    let (c_x_min, c_x_max) = (x_min - pad_x, x_max + pad_x);
    let (c_y_min, c_y_max) = (y_min - pad_y, y_max + pad_y);

    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        let prev = coords[(i + n - 1) % n];
        let curr = coords[i];
        let next = coords[(i + 1) % n];
        let normal = calculate_miter_normal(prev, curr, next);
        let dx_norm = (curr.0 - center_x) / width;
        let dy_norm = (curr.1 - center_y) / height;
        let center_dist = dx_norm.hypot(dy_norm) * 2.0;
        let mut expansion = max_expansion * (1.0 - 0.5 * center_dist).max(0.0);
        if strength < 0.0 {
            expansion = -expansion;
        }
        let nx = (curr.0 + expansion * normal.0).clamp(c_x_min, c_x_max);
        let ny = (curr.1 + expansion * normal.1).clamp(c_y_min, c_y_max);
        out.push((nx, ny));
    }
    out
}

fn transform_simple_glyph(
    font: &mut Font,
    gid: u32,
    scale: (f64, f64),
    translate_x: f64,
    thicken_strength: f64,
    target_width: u16,
    fallback_lsb: i16,
) -> Result<bool, PatchError> {
    let mut new_lsb = fallback_lsb;
    let mut changed = false;
    if let Some(glyf) = font.get::<Glyf>()?
        && let Some(glyph) = glyf.glyphs.get_mut(&gid)
        && glyph.number_of_contours > 0
    {
        for (x, y) in &mut glyph.coordinates {
            *x = *x * scale.0 + translate_x;
            *y *= scale.1;
        }
        if thicken_strength != 0.0 && !glyph.end_pts_of_contours.is_empty() {
            let mut thickened = Vec::with_capacity(glyph.coordinates.len());
            let mut start = 0usize;
            for &end in &glyph.end_pts_of_contours {
                let end_idx = (end as usize + 1).min(glyph.coordinates.len());
                if start < end_idx {
                    thickened.extend(apply_smart_thicken(
                        &glyph.coordinates[start..end_idx],
                        thicken_strength,
                    ));
                }
                start = end_idx;
            }
            glyph.coordinates = thickened;
        }
        let mut x_min = i64::MAX;
        let mut y_min = i64::MAX;
        let mut x_max = i64::MIN;
        let mut y_max = i64::MIN;
        for (x, y) in &mut glyph.coordinates {
            // Match fontTools `GlyphCoordinates.toInt()` (`otRound`: floor(v + 0.5)).
            let nx = (*x + 0.5).floor();
            let ny = (*y + 0.5).floor();
            *x = nx;
            *y = ny;
            let xi = nx as i64;
            let yi = ny as i64;
            x_min = x_min.min(xi);
            y_min = y_min.min(yi);
            x_max = x_max.max(xi);
            y_max = y_max.max(yi);
        }
        if x_min != i64::MAX {
            glyph.x_min = x_min;
            glyph.y_min = y_min;
            glyph.x_max = x_max;
            glyph.y_max = y_max;
            new_lsb = x_min as i16;
        }
        crate::cjk::clear_glyph_program(glyph);
        glyph.data = None;
        changed = true;
    }
    if changed && let Some(hmtx) = font.get::<Hmtx>()? {
        hmtx.set(gid, (target_width, new_lsb));
    }
    Ok(changed)
}

fn special_cjk_translate_x(glyph_name: &str, target_width: u16) -> f64 {
    if glyph_name.contains("quote") {
        if glyph_name.contains("right") {
            return target_width as f64 * 0.15;
        }
        if glyph_name.contains("left") {
            return target_width as f64 * -0.15;
        }
    }
    0.0
}

fn is_fullwidth_punctuation_codepoint(cp: u32) -> bool {
    FULLWIDTH_PUNCTUATION_RANGES
        .iter()
        .any(|&(start, end)| start <= cp && cp <= end)
}

fn collect_fullwidth_punctuation_gids(
    font: &mut Font,
    order: &GlyphOrder,
) -> Result<BTreeSet<u32>, PatchError> {
    let mut base_names: BTreeSet<String> = BTreeSet::new();
    if font.has::<Cmap>()
        && let Some(best) = font.get_best_cmap(&CMAP_PREFERENCES)?
    {
        for (cp, gid) in best {
            if is_fullwidth_punctuation_codepoint(cp) {
                base_names.insert(order.name(gid).into_owned());
            }
        }
    }

    let mut result: BTreeSet<u32> = BTreeSet::new();
    for (gid, name) in order.names().iter().enumerate() {
        if base_names.contains(name)
            || FALLBACK_FULLWIDTH_PUNCTUATION_GLYPHS.contains(&name.as_str())
        {
            result.insert(gid as u32);
            continue;
        }
        if !name.starts_with('.')
            && let Some((base, _)) = name.split_once('.')
            && base_names.contains(base)
        {
            result.insert(gid as u32);
        }
    }
    Ok(result)
}

fn has_unsafe_cjk_component(glyph: &Glyph) -> bool {
    for comp in &glyph.components {
        if !matches!(comp.placement, ComponentPlacement::Offset { .. }) {
            return true;
        }
        if let Some(m) = comp.transform
            && m != [[1.0, 0.0], [0.0, 1.0]]
        {
            return true;
        }
    }
    false
}

fn find_mismatched_cjk_composites(
    font: &mut Font,
    order: &GlyphOrder,
    metrics: &BTreeMap<u32, (u16, i16)>,
    config: &CjkTransformConfig,
    punctuation_factor: (f64, f64),
    punctuation_gids: &BTreeSet<u32>,
    special_gids: &BTreeSet<u32>,
) -> Result<Vec<u32>, PatchError> {
    let Some(glyf) = font.get::<Glyf>()? else {
        return Ok(Vec::new());
    };

    let glyph_transform = |gid: u32| -> ((f64, f64), f64, Option<u16>) {
        let Some(&(width, _)) = metrics.get(&gid) else {
            return ((1.0, 1.0), 0.0, None);
        };
        if width != 0 && width != config.match_width {
            return ((1.0, 1.0), 0.0, Some(width));
        }
        let name = order.name(gid);
        let tw = config
            .glyph_target_widths
            .get(name.as_ref())
            .copied()
            .unwrap_or(config.target_width);
        if special_gids.contains(&gid) {
            let tx = if width == config.match_width {
                special_cjk_translate_x(&name, tw)
            } else {
                0.0
            };
            return (
                (tw as f64 / config.match_width as f64, 1.0),
                tx,
                Some(width),
            );
        }
        let scale = if punctuation_gids.contains(&gid) {
            punctuation_factor
        } else {
            config.scale_factor
        };
        if width == 0 {
            return (scale, 0.0, Some(0));
        }
        let delta = (tw as f64 - (width as f64 * scale.0).round_ties_even()) / 2.0;
        (scale, delta, Some(width))
    };

    // Shared components often appear in many separate composites.
    let mut cache = vec![None; order.names().len()];
    let mut transform = |gid: u32| match cache.get_mut(gid as usize) {
        Some(slot) => *slot.get_or_insert_with(|| glyph_transform(gid)),
        None => glyph_transform(gid),
    };
    let mut result = Vec::new();
    for (&gid, glyph) in &glyf.glyphs {
        if !glyph.is_composite() {
            continue;
        }
        let Some(&(width, _)) = metrics.get(&gid) else {
            continue;
        };
        let selected = width == config.match_width || width == 0;
        if selected && (special_gids.contains(&gid) || has_unsafe_cjk_component(glyph)) {
            result.push(gid);
            continue;
        }
        // Each child is itself isolated from incompatible children below it.
        // Its cached transform therefore describes the final geometry of the
        // whole subtree; only direct edges need to be checked, even in a DAG.
        let (target_scale, target_delta, _) = transform(gid);
        if glyph.components.iter().any(|comp| {
            let (scale, delta, width) = transform(comp.glyph);
            (selected && special_gids.contains(&comp.glyph))
                || scale != target_scale
                || (width == Some(config.match_width) && delta != target_delta)
        }) {
            result.push(gid);
        }
    }
    Ok(result)
}
