pub mod instances;
pub mod merge;
pub mod outlines;
pub mod overlaps;
pub mod transform;
pub mod variable;

pub use instances::{
    InstanceSpec, SourceMasterTransform, instantiate_variable_font, instantiate_variable_font_batch,
};
pub use merge::{MergeResult, merge_ttfonts};
pub use outlines::convert_cff_fonts_to_glyf;
pub use overlaps::remove_overlaps_font;
pub use transform::{CjkTransformConfig, change_glyph_width_or_scale};
pub use variable::{merge_masters_into_vf, merge_vf};

/// Clear TrueType instructions while preserving an empty `Program` on simple glyphs
/// because `fontoxide-ttlib` requires `program.is_some()` when compiling simple glyphs.
pub(crate) fn clear_glyph_program(glyph: &mut fontoxide_ttlib::tables::glyf::Glyph) {
    if glyph.is_composite() {
        if glyph
            .program
            .as_ref()
            .is_some_and(|p| !p.bytecode.is_empty())
        {
            glyph.program = None;
        }
    } else if glyph.number_of_contours > 0 {
        let needs_clear = glyph
            .program
            .as_ref()
            .is_none_or(|p| !p.bytecode.is_empty());
        if needs_clear {
            glyph.program = Some(fontoxide_ttlib::tables::tt_program::Program::from_bytecode(
                &[],
            ));
        }
    }
}
