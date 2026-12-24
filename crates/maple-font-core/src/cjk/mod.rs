pub mod instances;
pub mod merge;
pub mod overlaps;

pub use instances::{InstanceSpec, instantiate_variable_font, instantiate_variable_font_batch};
pub use merge::{MergeResult, merge_ttfonts};
pub use overlaps::remove_overlaps_font;
