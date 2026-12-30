use fontoxide_ttlib::Font;
use fontoxide_ttlib::tables::{Fvar, Head, Os2};

use crate::PatchError;
use crate::patch::weights::detect_static_weight_key;

const ITALIC_BIT: u16 = 0;
const BOLD_BIT: u16 = 5;
const REGULAR_BIT: u16 = 6;
const OBLIQUE_BIT: u16 = 9;
const MAC_BOLD_BIT: u16 = 0;
const MAC_ITALIC_BIT: u16 = 1;

fn set_bit(value: u16, bit: u16, enabled: bool) -> u16 {
    let mask = 1u16 << bit;
    if enabled { value | mask } else { value & !mask }
}

/// Mirror `scripts/pipeline/format/ttf.py` legacy Thin/ExtraLight weight class mapping.
pub fn apply_legacy_thin_weight_class(font: &mut Font) -> Result<(), PatchError> {
    if font.has::<Fvar>() {
        return Ok(());
    }
    let weight = match detect_static_weight_key(font)?.as_deref() {
        Some("thin") => 250,
        Some("extralight") => 275,
        _ => return Ok(()),
    };
    if let Some(os2) = font.get::<Os2>()? {
        os2.us_weight_class = weight;
    }
    Ok(())
}

/// Mirror `scripts/font_ops/metadata.py::sync_ribbi_style_metadata`.
pub fn sync_ribbi_style_metadata(
    font: &mut Font,
    is_bold: bool,
    is_italic: bool,
    clear_oblique: bool,
) -> Result<(), PatchError> {
    if let Some(os2) = font.get::<Os2>()? {
        os2.fs_selection = set_bit(os2.fs_selection, ITALIC_BIT, is_italic);
        os2.fs_selection = set_bit(os2.fs_selection, BOLD_BIT, is_bold);
        os2.fs_selection = set_bit(os2.fs_selection, REGULAR_BIT, !is_italic && !is_bold);
        if clear_oblique && os2.version >= 4 {
            os2.fs_selection = set_bit(os2.fs_selection, OBLIQUE_BIT, false);
        }
    }
    if let Some(head) = font.get::<Head>()? {
        head.mac_style = set_bit(head.mac_style, MAC_BOLD_BIT, is_bold);
        head.mac_style = set_bit(head.mac_style, MAC_ITALIC_BIT, is_italic);
    }
    Ok(())
}
