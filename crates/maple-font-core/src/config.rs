use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

pub type FeatureFreezeMap = BTreeMap<String, FreezeStatus>;

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum FreezeStatus {
    #[default]
    Ignore,
    Enable,
    Disable,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum OutlineFormat {
    Glyf,
    Cff,
    Cff2,
    Unknown,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct VerticalMetrics {
    pub ascender: i16,
    pub descender: i16,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct NameInfo {
    pub family_name: Option<String>,
    pub subfamily_name: Option<String>,
    pub unique_id: Option<String>,
    pub full_name: Option<String>,
    pub version: Option<String>,
    pub postscript_name: Option<String>,
    pub preferred_family_name: Option<String>,
    pub preferred_subfamily_name: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FontInfo {
    pub outline_format: OutlineFormat,
    pub is_variable: bool,
    pub is_italic: bool,
    pub is_bold: bool,
    pub glyph_count: usize,
    pub units_per_em: Option<u16>,
    pub weight_class: Option<u16>,
    pub vertical_metrics: Option<VerticalMetrics>,
    pub names: NameInfo,
    pub features: Vec<String>,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct FeatureMetadata {
    pub moving_rules: Vec<String>,
    pub normal_enabled: Vec<String>,
    pub features: BTreeMap<String, String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CustomTagRule {
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct PatchConfig {
    /// Custom family name override. Leave empty to keep existing family name.
    pub family_name: Option<String>,
    /// Optional version string override (e.g. "8.004").
    pub font_version: Option<String>,
    /// Line height multiplier applied to baseline vertical metrics (1.0 = no change).
    pub line_height: f64,
    /// Optional explicit baseline `(ascender, descender)` to avoid cumulative rounding drift.
    pub base_vertical_metrics: Option<VerticalMetrics>,
    /// Feature freeze policy (`ignore` / `enable` / `disable`).
    pub feature_freeze: FeatureFreezeMap,
    /// Lookup-bearing feature tags whose lookups move into `calt` when `calt` is enabled.
    /// Defaults to the synced list from `sources/features/metadata.json` when omitted.
    pub moving_rules: Vec<String>,
    /// Swap `zero` and `zero.zero` outlines/metrics before baking feature freezes.
    pub standard_zero: bool,
    /// Remove built-in `tag_*.liga` lookups from `calt` (and skip `custom_tag`).
    pub remove_tag_liga: bool,
    /// Custom tag ligatures injected into `calt` (same `{source, target}` shape as `config.json`).
    pub custom_tag: Vec<CustomTagRule>,
    /// Custom weight mapping overrides (e.g. `{ "regular": 350, "bold": 650 }`).
    /// Updates `OS/2.usWeightClass` on static fonts, and `OS/2`, `fvar`, `avar`,
    /// and `STAT` on variable fonts.
    pub weight_mapping: BTreeMap<String, u16>,
    /// Map Thin (100) / ExtraLight (200) to legacy `OS/2.usWeightClass` values (250 / 275).
    pub legacy_thin_weight_class: bool,
    /// Unicode codepoint aliases: target codepoint (e.g. `0x2010`) -> source codepoint (e.g. `0x002D`).
    /// Accepts either numeric codepoints or `"0x..."` hex strings when deserialized via `codepoint_alias_hex`.
    pub codepoint_alias: BTreeMap<String, String>,
    /// Optional fixed Unix timestamp for deterministic `head.modified`.
    pub timestamp: Option<f64>,
    /// Optional style suffix tag appended to `nameID=3` (e.g. `"NF3.5.0;"`).
    pub extra_id_suffix: Option<String>,
    /// Preserve `nameID=3` from the original font and append freeze suffix instead of rebuilding it.
    pub append_freeze_suffix_only: bool,
}

impl Default for PatchConfig {
    fn default() -> Self {
        Self {
            family_name: None,
            font_version: None,
            line_height: 1.0,
            base_vertical_metrics: None,
            feature_freeze: BTreeMap::new(),
            moving_rules: default_moving_rules(),
            standard_zero: false,
            remove_tag_liga: false,
            custom_tag: Vec::new(),
            weight_mapping: BTreeMap::new(),
            legacy_thin_weight_class: false,
            codepoint_alias: BTreeMap::new(),
            timestamp: Some(0.0),
            extra_id_suffix: None,
            append_freeze_suffix_only: false,
        }
    }
}

pub fn default_moving_rules() -> Vec<String> {
    vec![
        "ss03".into(),
        "ss07".into(),
        "ss08".into(),
        "ss09".into(),
        "ss10".into(),
        "ss11".into(),
    ]
}

#[derive(Debug, Clone)]
pub struct PatchResult {
    pub bytes: Vec<u8>,
    pub warnings: Vec<String>,
}

impl PatchConfig {
    /// Build the canonical freeze suffix string (e.g. `"+ss01;-calt;"`).
    pub fn freeze_config_str(&self) -> String {
        let mut out = String::new();
        for (tag, status) in &self.feature_freeze {
            match status {
                FreezeStatus::Enable => {
                    out.push('+');
                    out.push_str(tag);
                    out.push(';');
                }
                FreezeStatus::Disable => {
                    out.push('-');
                    out.push_str(tag);
                    out.push(';');
                }
                FreezeStatus::Ignore => {
                    if tag == "calt" {
                        // calt only appears as `-calt;` when disabled.
                    }
                }
            }
        }
        out
    }

    /// Parse `codepoint_alias` hex strings (`"0xXXXX"`) into integer pairs.
    pub fn parsed_codepoint_aliases(&self) -> Result<BTreeMap<u32, u32>, String> {
        let mut out = BTreeMap::new();
        for (raw_alias, raw_source) in &self.codepoint_alias {
            let alias = parse_codepoint(raw_alias, "codepoint_alias key")?;
            let source = parse_codepoint(raw_source, "codepoint_alias value")?;
            if alias == source {
                return Err(format!("Codepoint alias cannot map to itself: {raw_alias}"));
            }
            out.insert(alias, source);
        }
        Ok(out)
    }
}

fn parse_codepoint(raw: &str, field: &str) -> Result<u32, String> {
    let hex = raw
        .strip_prefix("0x")
        .or_else(|| raw.strip_prefix("0X"))
        .ok_or_else(|| format!("{field} must use 0x-prefixed hex notation: {raw}"))?;
    if !(4..=6).contains(&hex.len()) || !hex.chars().all(|c| c.is_ascii_hexdigit()) {
        return Err(format!("Invalid Unicode codepoint for {field}: {raw}"));
    }
    let cp = u32::from_str_radix(hex, 16)
        .map_err(|_| format!("Invalid Unicode codepoint for {field}: {raw}"))?;
    if cp > 0x10_FFFF || (0xD800..=0xDFFF).contains(&cp) {
        return Err(format!("Invalid Unicode scalar for {field}: {raw}"));
    }
    Ok(cp)
}
