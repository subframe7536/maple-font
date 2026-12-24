pub mod instances;
pub mod merge;
pub mod outlines;
pub mod overlaps;
pub mod variable;

pub use instances::{InstanceSpec, instantiate_variable_font, instantiate_variable_font_batch};
pub use merge::{MergeResult, merge_ttfonts};
pub use outlines::convert_cff_fonts_to_glyf;
pub use overlaps::remove_overlaps_font;
pub use variable::{merge_masters_into_vf, merge_vf};
