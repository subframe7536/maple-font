use fontoxide_ttlib::tables::{Cff, Cff2, Fvar, Glyf, Gsub, Head, Hhea, Name, Os2};
use fontoxide_ttlib::{Font, ReadOptions, TableType, WriteOptions};

use crate::PatchError;
use crate::config::{FontInfo, NameInfo, OutlineFormat, PatchConfig, PatchResult, VerticalMetrics};

pub mod calt;
pub mod cmap;
pub mod feature;
pub mod metadata;
pub mod metrics;
pub mod names;
pub mod weights;

/// Inspect a compiled SFNT/WOFF font and return metadata for UI previews.
pub fn inspect_font(bytes: &[u8]) -> Result<FontInfo, PatchError> {
    let mut font = Font::read(bytes, ReadOptions::default())?;
    let outline_format = detect_outline_format(&font);
    let is_variable = font.has::<Fvar>();
    let glyph_count = font.glyph_count()?;

    let units_per_em = font.get::<Head>()?.map(|h| h.units_per_em);
    let (weight_class, is_bold, is_italic_os2) = match font.get::<Os2>()? {
        Some(os2) => (
            Some(os2.us_weight_class),
            (os2.fs_selection & (1 << 5)) != 0,
            (os2.fs_selection & (1 << 0)) != 0,
        ),
        None => (None, false, false),
    };
    let vertical_metrics = font.get::<Hhea>()?.map(|h| VerticalMetrics {
        ascender: h.ascent,
        descender: h.descent,
    });
    let names = read_name_info(&mut font)?;
    let is_italic = is_italic_os2
        || names
            .subfamily_name
            .as_deref()
            .is_some_and(|s| s.contains("Italic"));

    let mut features = Vec::new();
    if let Some(gsub) = font.get::<Gsub>()?
        && let Some(feature_list) = &gsub.table.feature_list
    {
        for rec in &feature_list.feature_record {
            let tag = rec.feature_tag.to_string();
            features.push(tag);
        }
        features.sort_unstable();
        features.dedup();
    }

    Ok(FontInfo {
        outline_format,
        is_variable,
        is_italic,
        is_bold,
        glyph_count,
        units_per_em,
        weight_class,
        vertical_metrics,
        names,
        features,
    })
}

/// Apply binary patches (feature freeze, line height, renaming, codepoint aliases,
/// weight class metadata) to a compiled TTF/OTF/variable font.
pub fn patch_font(bytes: &[u8], config: &PatchConfig) -> Result<PatchResult, PatchError> {
    let mut read_opts = ReadOptions::default();
    if config.timestamp.is_some() || cfg!(all(target_arch = "wasm32", target_os = "unknown")) {
        read_opts.recalc_timestamp = false;
    }
    let mut font = Font::read(bytes, read_opts)?;
    if let Some(ts) = config.timestamp {
        // OpenType LONGDATETIME counts seconds since 1904.
        let seconds = ts.floor() + 2_082_844_800.0;
        if !(0.0..i64::MAX as f64).contains(&seconds) {
            return Err(PatchError::InvalidConfig(
                "timestamp outside OpenType range".into(),
            ));
        }
        if let Some(head) = font.get::<Head>()? {
            head.modified = seconds as u64;
        }
    }
    let mut warnings = Vec::new();

    if config.standard_zero {
        feature::swap_standard_zero(&mut font, &mut warnings)?;
    }

    if !config.feature_freeze.is_empty() {
        feature::freeze_features(&mut font, config, &mut warnings)?;
    }

    calt::remove_calt_ligatures(&mut font, config, &mut warnings)?;
    calt::inject_custom_tags(&mut font, config, &mut warnings)?;

    if config.line_height != 1.0 {
        let base_metric = match &config.base_vertical_metrics {
            Some(m) => (m.ascender as f64, m.descender as f64),
            None => {
                let hhea = font
                    .get::<Hhea>()?
                    .ok_or(PatchError::MissingTable("hhea"))?;
                (hhea.ascent as f64, hhea.descent as f64)
            }
        };
        metrics::adjust_line_height(&mut font, config.line_height, base_metric)?;
    }

    if !config.codepoint_alias.is_empty() {
        let aliases = config
            .parsed_codepoint_aliases()
            .map_err(PatchError::InvalidConfig)?;
        if !cmap::try_alias_codepoints(&mut font, &aliases)? {
            warnings.push("Skipped codepoint aliases: no supported Unicode cmap".into());
        }
    }

    if !config.weight_mapping.is_empty() {
        weights::apply_weight_mapping(&mut font, config)?;
    }

    if config.legacy_thin_weight_class {
        metadata::apply_legacy_thin_weight_class(&mut font)?;
    }

    names::apply_name_updates(&mut font, config, &mut warnings)?;

    let write_opts = WriteOptions::default();
    let out = font.write(&write_opts)?;
    Ok(PatchResult {
        bytes: out,
        warnings,
    })
}

pub(crate) fn detect_outline_format(font: &Font) -> OutlineFormat {
    if font.contains(Glyf::TAG) {
        OutlineFormat::Glyf
    } else if font.contains(Cff2::TAG) {
        OutlineFormat::Cff2
    } else if font.contains(Cff::TAG) {
        OutlineFormat::Cff
    } else {
        OutlineFormat::Unknown
    }
}

pub(crate) fn read_win_name(name: &Name, name_id: u16) -> Option<String> {
    name.get_name(name_id, 3, 1, Some(0x0409))
        .map(|r| r.to_str_lossy())
        .or_else(|| name.get_debug_name(name_id))
}

fn read_name_info(font: &mut Font) -> Result<NameInfo, PatchError> {
    let Some(name) = font.get::<Name>()? else {
        return Ok(NameInfo::default());
    };
    Ok(NameInfo {
        family_name: read_win_name(name, 1),
        subfamily_name: read_win_name(name, 2),
        unique_id: read_win_name(name, 3),
        full_name: read_win_name(name, 4),
        version: read_win_name(name, 5),
        postscript_name: read_win_name(name, 6),
        preferred_family_name: read_win_name(name, 16),
        preferred_subfamily_name: read_win_name(name, 17),
    })
}
