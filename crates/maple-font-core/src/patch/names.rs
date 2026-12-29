use fontoxide_ttlib::Font;
use fontoxide_ttlib::cff::dict::Value as CffValue;
use fontoxide_ttlib::tables::{Cff, Fvar, Head, Name};

use crate::PatchError;
use crate::config::PatchConfig;
use crate::patch::read_win_name;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParsedStyle {
    pub family_suffix: String,
    pub legacy_style: String,
    pub preferred_style: String,
    pub is_skip_subfamily: bool,
    pub is_italic: bool,
}

/// Mirror `scripts/font_ops/names.py::parse_style_name`.
pub fn parse_style_name(style_name_compact: &str) -> ParsedStyle {
    let is_italic = style_name_compact.ends_with("Italic");
    let style_name = if is_italic && !style_name_compact.starts_with('I') {
        format!("{} Italic", style_name_compact.trim_end_matches("Italic"))
    } else {
        style_name_compact.to_string()
    };

    if matches!(
        style_name_compact,
        "Regular" | "Bold" | "Italic" | "BoldItalic"
    ) {
        return ParsedStyle {
            family_suffix: String::new(),
            legacy_style: style_name.clone(),
            preferred_style: style_name,
            is_skip_subfamily: true,
            is_italic,
        };
    }
    ParsedStyle {
        family_suffix: format!(" {}", style_name_compact.replace("Italic", "")),
        legacy_style: if is_italic { "Italic" } else { "Regular" }.to_string(),
        preferred_style: style_name,
        is_skip_subfamily: false,
        is_italic,
    }
}

/// Update `name` table (plus `fvar`, `CFF `, and `head.fontRevision`) based on `PatchConfig`.
pub fn apply_name_updates(
    font: &mut Font,
    config: &PatchConfig,
    warnings: &mut Vec<String>,
) -> Result<(), PatchError> {
    let freeze_suffix = config.freeze_config_str();
    let renaming = config
        .family_name
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty());
    let version_override = config
        .font_version
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty());

    if renaming.is_none()
        && version_override.is_none()
        && freeze_suffix.is_empty()
        && config.extra_id_suffix.is_none()
    {
        return Ok(());
    }

    if !font.has::<Name>() {
        return Ok(());
    }

    let is_variable = font.has::<Fvar>();

    let (
        orig_family,
        orig_subfamily,
        orig_unique_id,
        orig_version,
        orig_ps,
        orig_pref_family,
        orig_pref_style,
    ) = {
        let Some(name) = font.get::<Name>()? else {
            return Ok(());
        };
        (
            read_win_name(name, 1).unwrap_or_else(|| "Maple Mono".into()),
            read_win_name(name, 2).unwrap_or_else(|| "Regular".into()),
            read_win_name(name, 3).unwrap_or_default(),
            read_win_name(name, 5).unwrap_or_default(),
            read_win_name(name, 6).unwrap_or_else(|| "MapleMono-Regular".into()),
            read_win_name(name, 16),
            read_win_name(name, 17),
        )
    };

    let style_compact = orig_ps
        .rsplit_once('-')
        .map(|(_, s)| s.to_string())
        .unwrap_or_else(|| orig_subfamily.replace(' ', ""));
    let parsed = parse_style_name(&style_compact);

    let old_ps_prefix = orig_ps
        .rsplit_once('-')
        .map(|(p, _)| p.to_string())
        .unwrap_or_else(|| orig_ps.clone());

    let effective_version = version_override.unwrap_or(&orig_version).to_string();

    if let Some(new_base_family) = renaming {
        let new_compact = compact_name(new_base_family);
        if new_base_family.chars().count() > 31 {
            warnings.push(format!(
                "Family name '{}' exceeds 31 characters and may hit legacy Windows limits",
                new_base_family
            ));
        }

        let new_family_1 = if is_variable {
            new_base_family.to_string()
        } else {
            format!("{new_base_family}{}", parsed.family_suffix)
        };
        let new_style_2 = if is_variable {
            if parsed.is_italic {
                "Italic".to_string()
            } else {
                "Regular".to_string()
            }
        } else {
            parsed.legacy_style.clone()
        };
        let new_full_4 = format!("{new_base_family} {}", parsed.preferred_style);
        let new_ps_6 = if is_variable {
            format!("{new_compact}-{new_style_2}")
        } else {
            format!("{new_compact}-{style_compact}")
        };

        let mut suffix = String::new();
        if !config.append_freeze_suffix_only && is_variable && !orig_unique_id.contains("Variable;")
        {
            suffix.push_str("Variable;");
        }
        if let Some(extra) = &config.extra_id_suffix {
            suffix.push_str(extra);
        }
        suffix.push_str(&freeze_suffix);
        let unique_id = if config.append_freeze_suffix_only {
            format!("{orig_unique_id}{suffix}")
        } else {
            format!("{effective_version};SUBF;{new_ps_6};2026;FL830;{suffix}")
        };

        // Update variable font instance PostScript names in place before writing `name`.
        if is_variable {
            let instance_ps_ids: Vec<u16> = match font.get::<Fvar>()? {
                Some(fvar) => fvar
                    .instances
                    .iter()
                    .map(|i| i.postscript_name_id)
                    .filter(|&id| id >= 256)
                    .collect(),
                None => Vec::new(),
            };
            if let Some(name) = font.get::<Name>()? {
                for rec in &mut name.names {
                    if instance_ps_ids.contains(&rec.name_id) {
                        let val = rec.to_str_lossy();
                        if let Some(rest) = val.strip_prefix(&format!("{old_ps_prefix}-")) {
                            rec.string = format!("{new_compact}-{rest}").into();
                        }
                    }
                }
            }
        }

        if let Some(name) = font.get::<Name>()? {
            name.remove_names(None, Some(1), None, None);
            set_win_name(name, &new_family_1, 1);
            set_win_name(name, &new_style_2, 2);
            set_win_name(name, &unique_id, 3);
            set_win_name(name, &new_full_4, 4);
            set_win_name(name, &effective_version, 5);
            set_win_name(name, &new_ps_6, 6);

            if is_variable {
                set_win_name(name, new_base_family, 16);
                set_win_name(name, &new_style_2, 17);
                let variations_prefix = if parsed.is_italic {
                    format!("{new_compact}-Italic")
                } else {
                    new_compact.clone()
                };
                set_win_name(name, &variations_prefix, 25);
            } else if !parsed.is_skip_subfamily {
                set_win_name(name, new_base_family, 16);
                set_win_name(name, &parsed.preferred_style, 17);
            } else {
                name.remove_names(Some(16), None, None, None);
                name.remove_names(Some(17), None, None, None);
            }
        }

        // Sync CFF TopDict names when present.
        if let Some(cff_table) = font.get::<Cff>()? {
            if let Some(first_name) = cff_table.cff.font_names.first_mut() {
                *first_name =
                    normalize_postscript_name(&format!("{new_base_family}-{style_compact}"));
            }
            if let Some(top) = cff_table.cff.top_dicts.first_mut() {
                top.values
                    .insert("FamilyName", CffValue::Str(new_base_family.to_string()));
                top.values
                    .insert("FullName", CffValue::Str(new_full_4.clone()));
                top.values
                    .insert("version", CffValue::Str(effective_version.clone()));
            }
        }
    } else {
        // Keep existing family/style names; only update version and/or `nameID=3` suffix.
        let mut suffix_to_append = String::new();
        if let Some(extra) = &config.extra_id_suffix {
            suffix_to_append.push_str(extra);
        }
        suffix_to_append.push_str(&freeze_suffix);

        if let Some(name) = font.get::<Name>()? {
            if !suffix_to_append.is_empty() {
                let updated_id = format!("{orig_unique_id}{suffix_to_append}");
                set_win_name(name, &updated_id, 3);
            }
            if version_override.is_some() {
                set_win_name(name, &effective_version, 5);
            }
        }
        if version_override.is_some()
            && let Some(cff_table) = font.get::<Cff>()?
            && let Some(top) = cff_table.cff.top_dicts.first_mut()
        {
            top.values
                .insert("version", CffValue::Str(effective_version.clone()));
        }
        let _ = (orig_family, orig_pref_family, orig_pref_style);
    }

    if version_override.is_some() {
        sync_head_font_revision(font, &effective_version)?;
    }
    Ok(())
}

/// Mirror `scripts/font_ops/names.py::sync_head_font_revision`.
pub fn sync_head_font_revision(font: &mut Font, version: &str) -> Result<(), PatchError> {
    let Ok(parsed) = version.trim().parse::<f64>() else {
        return Ok(());
    };
    let rounded = (parsed * 1000.0).round() / 1000.0;
    if let Some(head) = font.get::<Head>()? {
        head.font_revision = rounded;
    }
    Ok(())
}

fn set_win_name(name: &mut Name, value: &str, name_id: u16) {
    name.set_name(value.to_string(), name_id, 3, 1, 0x0409);
}

fn compact_name(name: &str) -> String {
    name.chars().filter(|c| !c.is_whitespace()).collect()
}

fn normalize_postscript_name(name: &str) -> String {
    name.chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-')
        .collect()
}
