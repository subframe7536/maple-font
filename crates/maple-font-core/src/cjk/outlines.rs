use fontoxide_cu2qu::pens::Cu2QuMultiPen;
use fontoxide_pens::recording_pen::PenOp;
use fontoxide_pens::{Pen, RecordingPen};
use fontoxide_ttlib::pens::TtGlyphPen;
use fontoxide_ttlib::tables::glyf::Glyph;
use fontoxide_ttlib::tables::{Glyf, Loca, Maxp};
use fontoxide_ttlib::{Font, GlyphOrder, GlyphSet, ReadOptions, Tag, WriteOptions};
use rayon::prelude::*;

use crate::PatchError;

const DROP_TABLES_AFTER_CU2QU: [&[u8; 4]; 6] =
    [b"CFF ", b"CFF2", b"VORG", b"VVAR", b"vhea", b"vmtx"];

/// Convert one or more compatible CFF/CFF2 fonts jointly to TrueType `glyf` outlines
/// using `Cu2QuMultiPen` (`max_err = 1.0`, matching `scripts/cjk/outlines.py`).
///
/// The glyph conversion loop runs in parallel across CPU cores via `rayon`
/// while preserving identical contour direction reversal and compatibility checks.
pub fn convert_cff_fonts_to_glyf(font_bytes_list: &[Vec<u8>]) -> Result<Vec<Vec<u8>>, PatchError> {
    if font_bytes_list.is_empty() {
        return Ok(Vec::new());
    }

    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut fonts: Vec<Font> = font_bytes_list
        .iter()
        .map(|b| Font::read(b.as_slice(), read_opts.clone()).map_err(PatchError::from))
        .collect::<Result<Vec<_>, _>>()?;

    if !fonts[0].contains(Tag::new(b"CFF ")) && !fonts[0].contains(Tag::new(b"CFF2")) {
        return Ok(font_bytes_list.to_vec());
    }

    convert_fonts_to_glyf_in_place(&mut fonts)?;

    let mut outputs = Vec::with_capacity(fonts.len());
    for font in &mut fonts {
        outputs.push(font.write(&WriteOptions::default())?);
    }
    Ok(outputs)
}

/// Convert one or more loaded compatible CFF/CFF2 fonts jointly to `glyf` in place.
pub(crate) fn convert_fonts_to_glyf_in_place(fonts: &mut [Font]) -> Result<(), PatchError> {
    if fonts.is_empty() {
        return Ok(());
    }
    if !fonts[0].contains(Tag::new(b"CFF ")) && !fonts[0].contains(Tag::new(b"CFF2")) {
        return Ok(());
    }

    let shared_order: GlyphOrder = (*fonts[0].glyph_order()?).clone();
    let expected_names = shared_order.names().to_vec();
    for font in &mut fonts[1..] {
        let order = font.glyph_order()?;
        if order.names() != expected_names.as_slice() {
            return Err(PatchError::InvalidConfig(
                "CFF source master glyph orders must match before cu2qu".into(),
            ));
        }
    }

    // Keep a single drawing context per master, but bound temporary recordings
    // and converted outlines to one batch.
    let num_glyphs = expected_names.len();
    let sets = fonts
        .iter_mut()
        .map(GlyphSet::new)
        .collect::<Result<Vec<_>, _>>()?;
    let mut tables: Vec<_> = (0..sets.len()).map(|_| Glyf::default()).collect();
    const BATCH_SIZE: usize = 512;
    for (batch, names) in expected_names.chunks(BATCH_SIZE).enumerate() {
        let mut recordings = Vec::with_capacity(names.len());
        for name in names {
            let mut masters = Vec::with_capacity(sets.len());
            for set in &sets {
                let mut pen = RecordingPen::new();
                set.draw(name, &mut pen)?;
                masters.push(pen.value);
            }
            recordings.push(masters);
        }
        let converted = recordings
            .into_par_iter()
            .zip(names.par_iter())
            .map(|(masters, name)| {
                let refs: Vec<_> = masters.iter().map(Vec::as_slice).collect();
                convert_single_glyph_across_masters(name, &refs, &shared_order)
            })
            .collect::<Result<Vec<_>, _>>()?;
        for (index, glyphs) in converted.into_iter().enumerate() {
            let gid = (batch * BATCH_SIZE + index) as u32;
            for (table, mut glyph) in tables.iter_mut().zip(glyphs) {
                glyph.data = None;
                table.glyphs.insert(gid, glyph);
            }
        }
    }
    drop(sets);
    for (font, mut glyf) in fonts.iter_mut().zip(tables) {
        for gid in 0..num_glyphs {
            let num_contours = glyf
                .glyphs
                .get(&(gid as u32))
                .map(|g| g.number_of_contours)
                .unwrap_or(0);
            if num_contours != 0 {
                glyf.recalc_glyph_bounds(gid as u32, &shared_order)?;
            } else if let Some(g) = glyf.glyphs.get_mut(&(gid as u32)) {
                g.x_min = 0;
                g.y_min = 0;
                g.x_max = 0;
                g.y_max = 0;
            }
        }
        let loca = Loca::default();
        font.insert(Box::new(glyf));
        font.insert(Box::new(loca));
        for &tag in &DROP_TABLES_AFTER_CU2QU {
            font.remove(Tag::new(tag));
        }
        font.remove(Tag::new(b"CFF "));
        font.remove(Tag::new(b"CFF2"));
        font.sfnt_version = Tag::new(b"\0\x01\0\0");
        update_maxp_for_glyf(font, num_glyphs as u32)?;
    }

    Ok(())
}

fn convert_single_glyph_across_masters(
    glyph_name: &str,
    recordings: &[&[PenOp]],
    order: &GlyphOrder,
) -> Result<Vec<Glyph>, PatchError> {
    validate_compatible_recordings(glyph_name, recordings)?;
    let num_masters = recordings.len();
    let mut tt_pens: Vec<TtGlyphPen<'_>> = (0..num_masters)
        .map(|_| {
            let mut pen = TtGlyphPen::new(None);
            pen.output_implied_closing_line = true;
            pen
        })
        .collect();

    let pen_refs: Vec<&mut dyn Pen> = tt_pens.iter_mut().map(|p| p as &mut dyn Pen).collect();
    let mut multi_pen = Cu2QuMultiPen::new(pen_refs, 1.0, false);

    let cmd_count = recordings[0].len();
    for op_idx in 0..cmd_count {
        match &recordings[0][op_idx] {
            PenOp::MoveTo(_) => {
                let pts = recordings
                    .iter()
                    .map(|r| match &r[op_idx] {
                        PenOp::MoveTo(p) => *p,
                        _ => unreachable!(),
                    })
                    .collect();
                multi_pen.move_to(pts)?;
            }
            PenOp::LineTo(_) => {
                let pts = recordings
                    .iter()
                    .map(|r| match &r[op_idx] {
                        PenOp::LineTo(p) => *p,
                        _ => unreachable!(),
                    })
                    .collect();
                multi_pen.line_to(pts)?;
            }
            PenOp::CurveTo(_) => {
                let curves = recordings
                    .iter()
                    .map(|r| match &r[op_idx] {
                        PenOp::CurveTo(pts) => [pts[0], pts[1], pts[2]],
                        _ => unreachable!(),
                    })
                    .collect();
                multi_pen.curve_to(curves)?;
            }
            PenOp::QCurveTo(..) => {
                let curves = recordings
                    .iter()
                    .map(|r| match &r[op_idx] {
                        PenOp::QCurveTo(pts, end) => {
                            let mut all = pts.clone();
                            if let Some(p) = end {
                                all.push(*p);
                            }
                            all
                        }
                        _ => unreachable!(),
                    })
                    .collect();
                multi_pen.q_curve_to(curves)?;
            }
            PenOp::ClosePath => multi_pen.close_path()?,
            PenOp::EndPath => multi_pen.end_path()?,
            PenOp::AddComponent(name, _) => {
                let transforms: Vec<_> = recordings
                    .iter()
                    .map(|r| match &r[op_idx] {
                        PenOp::AddComponent(_, t) => *t,
                        _ => unreachable!(),
                    })
                    .collect();
                multi_pen.add_component(name, &transforms)?;
            }
            PenOp::AddVarComponent(..) => {
                return Err(PatchError::InvalidConfig(format!(
                    "Unsupported segment operation 'addVarComponent' while converting {glyph_name} from CFF to glyf"
                )));
            }
        }
    }

    drop(multi_pen);
    tt_pens
        .iter_mut()
        .map(|pen| {
            let mut glyph = pen.glyph(order)?;
            reverse_ttglyph_contours(&mut glyph);
            Ok(glyph)
        })
        .collect()
}

fn validate_compatible_recordings(
    glyph_name: &str,
    recordings: &[&[PenOp]],
) -> Result<(), PatchError> {
    if recordings.is_empty() {
        return Ok(());
    }
    let reference = recordings[0];
    for (m_idx, rec) in recordings.iter().enumerate().skip(1) {
        if rec.len() != reference.len() {
            return Err(PatchError::InvalidConfig(format!(
                "Incompatible source outlines for {glyph_name}: command count {} != {} (master 0 vs {m_idx})",
                reference.len(),
                rec.len()
            )));
        }
        for (op_idx, (ref_op, op)) in reference.iter().zip(rec.iter()).enumerate() {
            let compatible = match (ref_op, op) {
                (PenOp::MoveTo(_), PenOp::MoveTo(_))
                | (PenOp::LineTo(_), PenOp::LineTo(_))
                | (PenOp::ClosePath, PenOp::ClosePath)
                | (PenOp::EndPath, PenOp::EndPath) => true,
                (PenOp::CurveTo(a), PenOp::CurveTo(b)) => a.len() == b.len(),
                (PenOp::QCurveTo(a, ea), PenOp::QCurveTo(b, eb)) => {
                    a.len() == b.len() && ea.is_some() == eb.is_some()
                }
                (PenOp::AddComponent(na, _), PenOp::AddComponent(nb, _)) => na == nb,
                _ => false,
            };
            if !compatible {
                return Err(PatchError::InvalidConfig(format!(
                    "Incompatible source outlines for {glyph_name}: command #{op_idx} mismatch (master 0 vs {m_idx})"
                )));
            }
        }
    }
    Ok(())
}

/// Reverse contour winding while keeping the first point of each contour fixed,
/// matching `scripts/cjk/outlines.py::reverse_ttglyph_contours`.
pub(crate) fn reverse_ttglyph_contours(glyph: &mut Glyph) {
    if glyph.number_of_contours <= 0 {
        return;
    }
    let mut start = 0usize;
    for &end_raw in &glyph.end_pts_of_contours {
        let end = end_raw as usize;
        if end > start && end < glyph.coordinates.len() {
            glyph.coordinates[start + 1..=end].reverse();
            glyph.flags[start + 1..=end].reverse();
        }
        start = end + 1;
    }
}

fn update_maxp_for_glyf(font: &mut Font, num_glyphs: u32) -> Result<(), PatchError> {
    let mut maxp = font.get::<Maxp>()?.cloned().unwrap_or_default();
    maxp.table_version = 0x0001_0000;
    maxp.num_glyphs = num_glyphs;
    maxp.v1.max_zones = 2;
    font.insert(Box::new(maxp));
    Ok(())
}
