#[cfg(feature = "cjk")]
pub mod cjk;
pub mod config;
pub mod patch;

use std::sync::atomic::{AtomicU64, Ordering};

use fontoxide_ttlib::set_clock;

pub use config::{
    CustomTagRule, FeatureFreezeMap, FeatureMetadata, FontInfo, FreezeStatus, NameInfo,
    OutlineFormat, PatchConfig, PatchResult, VerticalMetrics,
};
pub use patch::{inspect_font, patch_font};

/// Library crate version reported across WASM and Python bindings.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

static FIXED_TIMESTAMP_BITS: AtomicU64 = AtomicU64::new(0);

fn fixed_clock() -> f64 {
    f64::from_bits(FIXED_TIMESTAMP_BITS.load(Ordering::Relaxed))
}

/// Override fontoxide's timestamp clock for deterministic output (and to avoid
/// system-clock issues on `wasm32-unknown-unknown`).
pub fn set_fixed_timestamp(unix_seconds: f64) {
    FIXED_TIMESTAMP_BITS.store(unix_seconds.to_bits(), Ordering::Relaxed);
    set_clock(fixed_clock);
}

#[derive(Debug, thiserror::Error)]
pub enum PatchError {
    #[error("font error: {0}")]
    Font(#[from] fontoxide_ttlib::Error),
    #[error("outline drawing error: {0}")]
    Pen(#[from] fontoxide_pens::Error),
    #[error("missing required table: {0}")]
    MissingTable(&'static str),
    #[error("invalid configuration: {0}")]
    InvalidConfig(String),
}
