use fontoxide_ttlib::remove_overlaps::{RemoveOverlapsOptions, remove_overlaps};
use fontoxide_ttlib::tables::glyf::Glyph;
use fontoxide_ttlib::tables::{Glyf, Hmtx};
use fontoxide_ttlib::{Font, ReadOptions, Tag, WriteOptions};
use rayon::prelude::*;

use crate::PatchError;

const CFF: Tag = Tag::new(b"CFF ");
const CFF2: Tag = Tag::new(b"CFF2");
const FLAG_OVERLAP_SIMPLE: u8 = 0x40;
const OVERLAP_COMPOUND: i64 = 0x0400;
const PARALLEL_SIMPLE_THRESHOLD: usize = 256;
const MIN_CHUNK_SIZE: usize = 64;
const MAX_CHUNK_SIZE: usize = 1024;

type ChunkOutput = Vec<(u32, Glyph, Option<(u16, i16)>)>;

fn glyph_has_overlap_flag(glyph: &Glyph) -> bool {
    if glyph.is_composite() {
        return glyph
            .components
            .iter()
            .any(|c| (c.flags & OVERLAP_COMPOUND) != 0);
    }
    glyph
        .flags
        .first()
        .is_some_and(|&f| (f & FLAG_OVERLAP_SIMPLE) != 0)
}

fn clear_glyph_overlap_flag(glyph: &mut Glyph) {
    if glyph.is_composite() {
        for comp in &mut glyph.components {
            comp.flags &= !OVERLAP_COMPOUND;
        }
    } else {
        for flag in &mut glyph.flags {
            *flag &= !FLAG_OVERLAP_SIMPLE;
        }
    }
}

/// Return true if any of the requested `glyf` glyphs still carries an overlap flag.
pub(crate) fn has_any_overlap_flag(
    font: &mut Font,
    glyph_names: &[String],
) -> Result<bool, PatchError> {
    if !font.has::<Glyf>() {
        return Ok(false);
    }
    let order = font.glyph_order()?;
    let Some(glyf) = font.get::<Glyf>()? else {
        return Ok(false);
    };
    for name in glyph_names {
        let Some(gid) = order.id(name) else {
            continue;
        };
        if let Some(glyph) = glyf.glyphs.get(&gid)
            && glyph_has_overlap_flag(glyph)
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn clear_overlap_flags_for_names(
    font: &mut Font,
    glyph_names: &[String],
) -> Result<(), PatchError> {
    let order = font.glyph_order()?;
    let Some(glyf) = font.get::<Glyf>()? else {
        return Ok(());
    };
    for name in glyph_names {
        let Some(gid) = order.id(name) else {
            continue;
        };
        if let Some(glyph) = glyf.glyphs.get_mut(&gid) {
            clear_glyph_overlap_flag(glyph);
        }
    }
    Ok(())
}

/// Remove overlapping contours/components in place, parallelizing independent
/// simple glyphs (`number_of_contours > 0`) across `rayon` workers using
/// lightweight per-chunk fonts so `GlyphSet` stays small and zero extra
/// crates are needed.
pub(crate) fn remove_overlaps_in_place(
    font: &mut Font,
    glyph_names: Option<Vec<String>>,
    remove_hinting: bool,
    ignore_errors: bool,
) -> Result<(), PatchError> {
    let options = RemoveOverlapsOptions {
        glyph_names: glyph_names.clone(),
        remove_hinting,
        ignore_errors,
        remove_unused_subroutines: true,
    };

    let has_glyf = font.has::<Glyf>();
    let has_cff = font.contains(CFF) || font.contains(CFF2);
    if !has_glyf || has_cff || !font.has::<Hmtx>() {
        remove_overlaps(font, &options)?;
        return Ok(());
    }

    let order = font.glyph_order()?;
    let target_names = glyph_names.unwrap_or_else(|| order.names().to_vec());

    let mut simple = Vec::new();
    let mut composites: Vec<String> = Vec::new();
    let mut empty_gids: Vec<u32> = Vec::new();

    let (padding, extended) = {
        let glyf = font
            .get::<Glyf>()?
            .ok_or_else(|| PatchError::InvalidConfig("missing glyf table".into()))?;
        (glyf.padding, glyf.extended)
    };

    for name in &target_names {
        let Some(gid) = order.id(name) else {
            remove_overlaps(font, &options)?;
            return Ok(());
        };
        let (is_simple, is_comp) = {
            let Some(glyf) = font.get::<Glyf>()? else {
                continue;
            };
            let Some(g) = glyf.glyphs.get(&gid) else {
                continue;
            };
            (g.number_of_contours > 0, g.is_composite())
        };
        if is_simple {
            let metric = font.get::<Hmtx>()?.and_then(|h| h.get(gid));
            simple.push((gid, name.as_str(), metric));
        } else if is_comp {
            composites.push(name.clone());
        } else {
            empty_gids.push(gid);
        }
    }

    if simple.len() < PARALLEL_SIMPLE_THRESHOLD {
        remove_overlaps(font, &options)?;
        if !ignore_errors {
            clear_overlap_flags_for_names(font, &target_names)?;
        }
        return Ok(());
    }

    let target_chunks = (rayon::current_num_threads() * 4).max(1);
    let chunk_size = simple
        .len()
        .div_ceil(target_chunks)
        .clamp(MIN_CHUNK_SIZE, MAX_CHUNK_SIZE);

    let glyf = &*font.require::<Glyf>()?;
    let chunk_results: Result<Vec<ChunkOutput>, PatchError> = simple
        .par_chunks(chunk_size)
        .map(|chunk| {
            process_simple_chunk(
                chunk,
                glyf,
                padding,
                extended,
                remove_hinting,
                ignore_errors,
            )
        })
        .collect();

    let results = chunk_results?;
    for chunk_out in results {
        for (orig_gid, glyph, metric) in chunk_out {
            if let Some(glyf) = font.get::<Glyf>()? {
                glyf.glyphs.insert(orig_gid, glyph);
            }
            if let (Some(m), Some(hmtx)) = (metric, font.get::<Hmtx>()?) {
                hmtx.set(orig_gid, m);
            }
        }
    }

    if remove_hinting && let Some(glyf) = font.get::<Glyf>()? {
        for gid in empty_gids {
            if let Some(glyph) = glyf.glyphs.get_mut(&gid) {
                glyph.trim_ext(true, extended)?;
            }
        }
    }

    if !composites.is_empty() {
        let comp_options = RemoveOverlapsOptions {
            glyph_names: Some(composites),
            remove_hinting,
            ignore_errors,
            remove_unused_subroutines: true,
        };
        remove_overlaps(font, &comp_options)?;
    }

    if !ignore_errors {
        clear_overlap_flags_for_names(font, &target_names)?;
    }

    Ok(())
}

fn process_simple_chunk(
    chunk: &[(u32, &str, Option<(u16, i16)>)],
    source: &Glyf,
    padding: u8,
    extended: bool,
    remove_hinting: bool,
    ignore_errors: bool,
) -> Result<ChunkOutput, PatchError> {
    let mut chunk_font = Font::new();
    let mut chunk_names = Vec::with_capacity(chunk.len());
    let mut chunk_glyf = Glyf {
        glyphs: Default::default(),
        padding,
        extended,
    };
    let mut chunk_hmtx = Hmtx::default();

    for (local_gid, (orig_gid, name, metric)) in chunk.iter().enumerate() {
        let lgid = local_gid as u32;
        chunk_names.push((*name).to_owned());
        chunk_glyf
            .glyphs
            .insert(lgid, source.glyphs[orig_gid].clone());
        if let Some(m) = metric {
            chunk_hmtx.set(lgid, *m);
        }
    }

    chunk_font.set_glyph_order(chunk_names.clone());
    chunk_font.insert(Box::new(chunk_glyf));
    chunk_font.insert(Box::new(chunk_hmtx));

    let chunk_options = RemoveOverlapsOptions {
        glyph_names: Some(chunk_names),
        remove_hinting,
        ignore_errors,
        remove_unused_subroutines: false,
    };
    remove_overlaps(&mut chunk_font, &chunk_options)?;

    let mut out = Vec::with_capacity(chunk.len());
    for (local_gid, (orig_gid, _name, _metric)) in chunk.iter().enumerate() {
        let lgid = local_gid as u32;
        let glyph = chunk_font
            .get::<Glyf>()?
            .and_then(|g| g.glyphs.remove(&lgid))
            .ok_or_else(|| PatchError::InvalidConfig("missing glyph in overlap chunk".into()))?;
        let metric = chunk_font.get::<Hmtx>()?.and_then(|h| h.get(lgid));
        out.push((*orig_gid, glyph, metric));
    }
    Ok(out)
}

/// Remove overlapping contours/components using pure-Rust `linesweeper`
/// (`fontoxide-ttlib/pathops`).
pub fn remove_overlaps_font(
    font_bytes: &[u8],
    glyph_names: Option<Vec<String>>,
    remove_hinting: bool,
    ignore_errors: bool,
) -> Result<Vec<u8>, PatchError> {
    let mut font = Font::read(font_bytes.to_vec(), ReadOptions::default())?;
    remove_overlaps_in_place(&mut font, glyph_names, remove_hinting, ignore_errors)?;
    Ok(font.write(&WriteOptions::default())?)
}

#[cfg(test)]
mod tests {
    use fontoxide_ttlib::Font;
    use fontoxide_ttlib::tables::glyf::{ComponentPlacement, Glyph, GlyphComponent, Number};
    use fontoxide_ttlib::tables::{Glyf, Hmtx};

    use super::*;

    fn make_two_overlapping_squares() -> Glyph {
        let mut g = Glyph::default();
        g.number_of_contours = 2;
        g.coordinates = vec![
            (0.0, 0.0),
            (0.0, 100.0),
            (100.0, 100.0),
            (100.0, 0.0),
            (50.0, 0.0),
            (50.0, 100.0),
            (150.0, 100.0),
            (150.0, 0.0),
        ];
        g.end_pts_of_contours = vec![3, 7];
        g.flags = vec![1; 8];
        g.x_min = 0;
        g.y_min = 0;
        g.x_max = 150;
        g.y_max = 100;
        g
    }

    #[test]
    fn parallel_remove_overlaps_matches_sequential_for_simple_and_composite() {
        let count = PARALLEL_SIMPLE_THRESHOLD + 40;
        let mut names = Vec::with_capacity(count + 2);
        let mut glyf = Glyf::default();
        let mut hmtx = Hmtx::default();

        names.push(".notdef".to_string());
        glyf.glyphs.insert(0, Glyph::default());
        hmtx.set(0, (600, 0));

        for i in 1..=count {
            names.push(format!("g{i}"));
            glyf.glyphs.insert(i as u32, make_two_overlapping_squares());
            hmtx.set(i as u32, (600, 0));
        }

        let comp_gid = (count + 1) as u32;
        names.push("comp".to_string());
        let mut comp = Glyph::default();
        comp.number_of_contours = -1;
        comp.components = vec![
            GlyphComponent {
                glyph: 1,
                flags: 0,
                placement: ComponentPlacement::Offset {
                    x: Number::Int(0),
                    y: Number::Int(0),
                },
                transform: None,
            },
            GlyphComponent {
                glyph: 2,
                flags: 0,
                placement: ComponentPlacement::Offset {
                    x: Number::Int(80),
                    y: Number::Int(0),
                },
                transform: None,
            },
        ];
        glyf.glyphs.insert(comp_gid, comp);
        hmtx.set(comp_gid, (600, 0));

        let mut par_font = Font::new();
        par_font.set_glyph_order(names.clone());
        par_font.insert(Box::new(glyf.clone()));
        par_font.insert(Box::new(hmtx.clone()));

        let mut seq_font = Font::new();
        seq_font.set_glyph_order(names);
        seq_font.insert(Box::new(glyf));
        seq_font.insert(Box::new(hmtx));

        remove_overlaps_in_place(&mut par_font, None, true, false).unwrap();
        let seq_opts = RemoveOverlapsOptions::default();
        remove_overlaps(&mut seq_font, &seq_opts).unwrap();

        assert_eq!(
            par_font.get::<Glyf>().unwrap().unwrap().glyphs.get(&1),
            seq_font.get::<Glyf>().unwrap().unwrap().glyphs.get(&1)
        );
        assert_eq!(
            par_font
                .get::<Glyf>()
                .unwrap()
                .unwrap()
                .glyphs
                .get(&comp_gid),
            seq_font
                .get::<Glyf>()
                .unwrap()
                .unwrap()
                .glyphs
                .get(&comp_gid)
        );
        assert_eq!(
            par_font
                .get::<Glyf>()
                .unwrap()
                .unwrap()
                .glyphs
                .get(&1)
                .unwrap()
                .number_of_contours,
            1
        );
    }
}
