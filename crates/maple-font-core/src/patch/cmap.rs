use std::collections::BTreeMap;

use fontoxide_ttlib::Font;
use fontoxide_ttlib::tables::cmap::DEFAULT_CMAP_PREFERENCES;
use fontoxide_ttlib::tables::{Cmap, CmapSubtable, Os2};

use crate::PatchError;

/// Mirror `scripts/font_ops/opentype.py::alias_codepoints`.
pub fn alias_codepoints(
    font: &mut Font,
    code_mapping: &BTreeMap<u32, u32>,
) -> Result<(), PatchError> {
    try_alias_codepoints(font, code_mapping).map(|_| ())
}

// UVS and unknown formats cannot provide a writable codepoint-to-glyph mapping.
fn max_codepoint(table: &CmapSubtable) -> Option<u32> {
    if !table.is_unicode() || table.is_symbol() {
        return None;
    }
    match table.format {
        0 => Some(0xff),
        2 | 4 | 6 => Some(0xffff),
        12 | 13 => Some(0x10ffff),
        _ => None,
    }
}

/// Returns false if there is no supported Unicode base cmap to patch.
pub(super) fn try_alias_codepoints(
    font: &mut Font,
    code_mapping: &BTreeMap<u32, u32>,
) -> Result<bool, PatchError> {
    if code_mapping.is_empty() {
        return Ok(true);
    }
    let Some(cmap) = font.get::<Cmap>()? else {
        return Ok(false);
    };
    let Some(best_cmap) = DEFAULT_CMAP_PREFERENCES
        .iter()
        .find_map(|&(platform, encoding)| {
            cmap.tables
                .iter()
                .find(|t| {
                    t.platform_id == platform
                        && t.plat_enc_id == encoding
                        && max_codepoint(t).is_some()
                })
                .map(|t| t.cmap.clone())
        })
    else {
        return Ok(false);
    };
    let dst_glyphs: BTreeMap<u32, u32> = code_mapping
        .iter()
        .filter_map(|(src, dst)| best_cmap.get(dst).map(|&gid| (*src, gid)))
        .collect();
    if dst_glyphs.is_empty() {
        return Ok(true);
    }

    let max_cp = cmap
        .tables
        .iter()
        .filter_map(max_codepoint)
        .max()
        .unwrap_or_default();
    if dst_glyphs.keys().next_back().is_some_and(|&cp| cp > max_cp) {
        let mut full = CmapSubtable::new(12);
        full.platform_id = 3;
        full.plat_enc_id = 10;
        full.language = Some(0);
        full.cmap = best_cmap;
        cmap.tables.push(full);
    }

    for table in &mut cmap.tables {
        let Some(max_cp) = max_codepoint(table) else {
            continue;
        };
        let byte_gids = table.format == 0;
        let map = table.cmap_mut();
        for (&cp, &gid) in dst_glyphs.range(..=max_cp) {
            if !byte_gids || gid <= 0xff {
                map.insert(cp, gid);
            }
        }
    }
    // Loading OS/2 also ensures its compiler refreshes first/last character indices.
    let unicodes = cmap
        .tables
        .iter()
        .filter(|t| max_codepoint(t).is_some())
        .flat_map(|t| t.cmap.keys().copied())
        .collect();
    if let Some(os2) = font.get::<Os2>()? {
        os2.recalc_unicode_ranges(&unicodes, false)?;
        if os2.version >= 1 {
            os2.recalc_code_page_ranges(&unicodes, false)?;
        }
    }
    Ok(true)
}
