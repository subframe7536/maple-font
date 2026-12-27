use std::fs;
use std::io::Write;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

use crate::PatchError;

pub mod instances;
pub mod merge;
pub mod outlines;
pub mod overlaps;
pub mod transform;
pub mod variable;

pub use instances::{
    InstanceSpec, SourceMasterTransform, instantiate_cff2_masters_to_glyf_files,
    instantiate_variable_font, instantiate_variable_font_batch,
    instantiate_variable_font_batch_to_files,
};
pub use merge::{MergeFileResult, MergeResult, merge_ttfonts, merge_ttfonts_files};
pub use outlines::convert_cff_fonts_to_glyf;
pub use overlaps::remove_overlaps_font;
pub use transform::{CjkTransformConfig, change_glyph_width_or_scale};
pub use variable::{merge_masters_into_vf, merge_masters_into_vf_files, merge_vf, merge_vf_files};

static ATOMIC_TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// Atomically write `bytes` to `path` via a sibling temporary file and rename.
pub(crate) fn write_bytes_atomic(path: &Path, bytes: &[u8]) -> Result<(), PatchError> {
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent)
        .map_err(|e| PatchError::InvalidConfig(format!("create_dir_all failed: {e}")))?;
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("output.ttf");
    let seq = ATOMIC_TEMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp_path = parent.join(format!(".{file_name}.tmp-{}-{seq}", std::process::id()));

    let write_res = (|| -> std::io::Result<()> {
        let mut file = fs::File::create(&tmp_path)?;
        file.write_all(bytes)?;
        file.sync_data()?;
        Ok(())
    })();
    if let Err(err) = write_res {
        let _ = fs::remove_file(&tmp_path);
        return Err(PatchError::InvalidConfig(format!(
            "failed to write temporary file {}: {err}",
            tmp_path.display()
        )));
    }
    if let Err(err) = fs::rename(&tmp_path, path) {
        let _ = fs::remove_file(&tmp_path);
        return Err(PatchError::InvalidConfig(format!(
            "failed to rename {} to {}: {err}",
            tmp_path.display(),
            path.display()
        )));
    }
    Ok(())
}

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
