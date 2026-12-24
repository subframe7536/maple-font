use std::collections::BTreeMap;
use std::sync::Arc;

use fontoxide_ttlib::scale_upem::scale_upem;
use fontoxide_ttlib::{Font, ReadOptions, Tag, WriteOptions};
use fontoxide_varlib::instancer::{
    AxisLimits, AxisTriple, InstancerOptions, OverlapMode,
    instantiate_variable_font as varlib_instantiate,
};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::PatchError;

/// Specification for instantiating a variable font into a static or partial instance.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct InstanceSpec {
    /// Axis user coordinates to pin (e.g. `{"wght": 400.0}`).
    pub axes: BTreeMap<String, f64>,
    /// Perform IUP optimization on remaining `gvar` deltas.
    pub optimize: bool,
    /// Pin any unmentioned axes to their defaults to emit a static font.
    pub make_static: bool,
    /// Update `name` table and style bits from `STAT` axis values.
    pub update_font_names: bool,
    /// Downgrade `CFF2` to `CFF ` for a full static instance.
    pub downgrade_cff2: bool,
    /// Remove overlaps during instancing (uses `linesweeper`).
    pub remove_overlaps: bool,
    /// Optional target `head.unitsPerEm` scaling applied after instancing.
    pub target_upem: Option<u16>,
    /// Optional table tags (4 ASCII chars each) to drop after instancing.
    pub drop_tables: Vec<String>,
}

impl Default for InstanceSpec {
    fn default() -> Self {
        Self {
            axes: BTreeMap::new(),
            optimize: true,
            make_static: true,
            update_font_names: false,
            downgrade_cff2: false,
            remove_overlaps: false,
            target_upem: None,
            drop_tables: Vec::new(),
        }
    }
}

/// Instantiate a variable font from raw bytes according to `spec`.
pub fn instantiate_variable_font(
    font_bytes: &[u8],
    spec: &InstanceSpec,
) -> Result<Vec<u8>, PatchError> {
    let shared: Arc<[u8]> = Arc::from(font_bytes.to_vec());
    instantiate_from_arc(shared, spec)
}

/// Instantiate multiple specs from the same variable font in parallel via `rayon`.
pub fn instantiate_variable_font_batch(
    font_bytes: &[u8],
    specs: &[InstanceSpec],
) -> Result<Vec<Vec<u8>>, PatchError> {
    let shared: Arc<[u8]> = Arc::from(font_bytes.to_vec());
    specs
        .par_iter()
        .map(|spec| instantiate_from_arc(Arc::clone(&shared), spec))
        .collect()
}

fn instantiate_from_arc(data: Arc<[u8]>, spec: &InstanceSpec) -> Result<Vec<u8>, PatchError> {
    let mut read_opts = ReadOptions::default();
    read_opts.recalc_timestamp = false;
    let mut font = Font::read(data, read_opts)?;

    let limits: AxisLimits = spec
        .axes
        .iter()
        .map(|(tag, &value)| (tag.clone(), Some(AxisTriple::pin(value))))
        .collect();
    let options = InstancerOptions {
        optimize: spec.optimize,
        overlap: if spec.remove_overlaps {
            OverlapMode::Remove
        } else {
            OverlapMode::KeepAndSetFlags
        },
        make_static: spec.make_static,
        update_font_names: spec.update_font_names,
        downgrade_cff2: spec.downgrade_cff2,
    };

    varlib_instantiate(&mut font, &limits, &options)
        .map_err(|e| PatchError::InvalidConfig(format!("instancer failed: {e}")))?;

    if let Some(target_upem) = spec.target_upem {
        let current_upem = font
            .get::<fontoxide_ttlib::tables::Head>()?
            .map(|h| h.units_per_em);
        if current_upem != Some(target_upem) {
            scale_upem(&mut font, target_upem)?;
        }
    }

    for tag_str in &spec.drop_tables {
        let bytes: [u8; 4] = tag_str.as_bytes().try_into().map_err(|_| {
            PatchError::InvalidConfig(format!("drop_tables tag must be 4 ASCII bytes: {tag_str}"))
        })?;
        font.remove(Tag::new(&bytes));
    }

    Ok(font.write(&WriteOptions::default())?)
}
