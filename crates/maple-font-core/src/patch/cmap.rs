use std::collections::BTreeMap;

use fontoxide_ttlib::Font;
use fontoxide_ttlib::tables::{Cmap, CmapSubtable, Os2};

use crate::PatchError;

/// Mirror `scripts/font_ops/opentype.py::alias_codepoints`.
pub fn alias_codepoints(
    font: &mut Font,
    code_mapping: &BTreeMap<u32, u32>,
) -> Result<(), PatchError> {
    if code_mapping.is_empty() {
        return Ok(());
    }
    let Some(best_cmap) = font.get_best_cmap(&[(3, 10), (3, 1), (0, 4), (0, 3)])? else {
        return Ok(());
    };
    let dst_glyphs: BTreeMap<u32, u32> = code_mapping
        .iter()
        .filter_map(|(src, dst)| best_cmap.get(dst).map(|&gid| (*src, gid)))
        .collect();
    if dst_glyphs.is_empty() {
        return Ok(());
    }

    let Some(cmap) = font.get::<Cmap>()? else {
        return Ok(());
    };

    let needs_full_cmap = dst_glyphs.keys().any(|&cp| cp > 0xFFFF)
        && !cmap
            .tables
            .iter()
            .any(|t| t.is_unicode() && !t.is_symbol() && matches!(t.format, 10 | 12 | 13));

    if needs_full_cmap {
        let mut full = CmapSubtable::new(12);
        full.platform_id = 3;
        full.plat_enc_id = 10;
        full.language = Some(0);
        *full.cmap_mut() = best_cmap;
        cmap.tables.push(full);
    }

    for table in &mut cmap.tables {
        if !table.is_unicode() || table.is_symbol() || table.format == 14 {
            continue;
        }
        let fmt = table.format;
        let map = table.cmap_mut();
        for (&cp, &gid) in &dst_glyphs {
            let fits = match fmt {
                0 => cp <= 0xFF,
                2 | 4 | 6 => cp <= 0xFFFF,
                _ => true,
            };
            if fits {
                map.insert(cp, gid);
            }
        }
    }
    // Loading OS/2 also ensures its compiler refreshes first/last character indices.
    let unicodes = cmap
        .tables
        .iter()
        .filter(|t| t.is_unicode() && !t.is_symbol() && t.format != 14)
        .flat_map(|t| t.cmap.keys().copied())
        .collect();
    if let Some(os2) = font.get::<Os2>()? {
        os2.recalc_unicode_ranges(&unicodes, false)?;
        if os2.version >= 1 {
            os2.recalc_code_page_ranges(&unicodes, false)?;
        }
    }
    Ok(())
}
