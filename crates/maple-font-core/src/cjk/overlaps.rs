use fontoxide_ttlib::remove_overlaps::{RemoveOverlapsOptions, remove_overlaps};
use fontoxide_ttlib::{Font, ReadOptions, WriteOptions};

use crate::PatchError;

/// Remove overlapping contours/components using pure-Rust `linesweeper`
/// (`fontoxide-ttlib/pathops`).
pub fn remove_overlaps_font(
    font_bytes: &[u8],
    glyph_names: Option<Vec<String>>,
    remove_hinting: bool,
    ignore_errors: bool,
) -> Result<Vec<u8>, PatchError> {
    let mut font = Font::read(font_bytes.to_vec(), ReadOptions::default())?;
    let options = RemoveOverlapsOptions {
        glyph_names,
        remove_hinting,
        ignore_errors,
        remove_unused_subroutines: true,
    };
    remove_overlaps(&mut font, &options)?;
    Ok(font.write(&WriteOptions::default())?)
}
