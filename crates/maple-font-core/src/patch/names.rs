use std::fmt::Write;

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

    // Upright CJK variable faces end in a locale (e.g. MapleMono-NF-CN).
    let ps_parts = orig_ps
        .rsplit_once('-')
        .filter(|(_, style)| !is_variable || matches!(*style, "Regular" | "Italic"));
    let fallback_style = if is_variable {
        orig_pref_style.as_ref().unwrap_or(&orig_subfamily)
    } else {
        &orig_subfamily
    };
    let style_compact = ps_parts
        .map(|(_, s)| s.to_string())
        .unwrap_or_else(|| fallback_style.replace(' ', ""));
    let parsed = parse_style_name(&style_compact);

    let old_ps_prefix = ps_parts.map_or(orig_ps.as_str(), |(prefix, _)| prefix);

    let effective_version = version_override.unwrap_or(&orig_version).to_string();

    if let Some(new_base_family) = renaming {
        let ps_family = postscript_component(new_base_family);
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
        let new_ps_6 = postscript_name(
            &ps_family,
            if is_variable {
                &new_style_2
            } else {
                &style_compact
            },
        );

        let mut suffix = String::new();
        if !config.append_freeze_suffix_only && is_variable {
            suffix.push_str("Variable;");
        }
        if let Some(extra) = &config.extra_id_suffix {
            suffix.push_str(extra);
        }
        suffix.push_str(&freeze_suffix);
        let unique_id = if config.append_freeze_suffix_only {
            append_unique_id_suffix(&orig_unique_id, &suffix)
        } else {
            format!("{effective_version};SUBF;{new_ps_6};2026;FL830;{suffix}")
        };

        // Update variable font instance PostScript names in place before writing `name`.
        if is_variable {
            let instances: Vec<_> = font
                .require::<Fvar>()?
                .instances
                .iter()
                .filter(|i| (256..=32767).contains(&i.postscript_name_id))
                .map(|i| (i.postscript_name_id, i.subfamily_name_id))
                .collect();
            let old_prefix = format!("{old_ps_prefix}-");
            if let Some(name) = font.get::<Name>()? {
                for (ps_id, style_id) in instances {
                    let style = read_win_name(name, ps_id)
                        .and_then(|s| s.strip_prefix(&old_prefix).map(str::to_owned))
                        .or_else(|| read_win_name(name, style_id));
                    if let Some(style) = style {
                        set_shared_name(name, &postscript_name(&ps_family, &style), ps_id);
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
            set_shared_name(name, &new_ps_6, 6);

            if is_variable {
                set_win_name(name, new_base_family, 16);
                set_win_name(name, &new_style_2, 17);
                // ID 25 only allows ASCII letters and digits (max 63 bytes), even on italic faces.
                let prefix = variation_ps_prefix(new_base_family, parsed.is_italic);
                set_shared_name(name, &prefix, 25);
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
                first_name.clone_from(&new_ps_6);
            }
            if let Some(top) = cff_table.cff.top_dicts.first_mut() {
                // CFF String INDEX cannot encode Unicode display names. Keep those in `name`.
                let cff_family = cff_ascii_name(new_base_family, &ps_family);
                let cff_full = cff_ascii_name(&new_full_4, &new_ps_6);
                top.values.insert("FamilyName", CffValue::Str(cff_family));
                top.values.insert("FullName", CffValue::Str(cff_full));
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
                let updated_id = append_unique_id_suffix(&orig_unique_id, &suffix_to_append);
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

// These identifiers must agree across languages and platform encodings.
fn set_shared_name(name: &mut Name, value: &str, id: u16) {
    for record in &mut name.names {
        if record.name_id == id {
            record.string = value.to_string().into();
        }
    }
    set_win_name(name, value, id);
}

fn ascii_component(name: &str, allowed: impl Fn(char) -> bool) -> String {
    let mut filtered = String::new();
    for c in name.chars() {
        if allowed(c) {
            filtered.push(c);
        } else if !c.is_ascii() && !c.is_whitespace() {
            write!(filtered, "U{:X}U", c as u32).unwrap();
        }
    }
    if !filtered.is_empty() {
        return filtered;
    }
    // Preserve an identity for non-Latin names rather than renaming all of them "Maple".
    let mut encoded = String::from("U");
    for c in name.chars() {
        write!(encoded, "{:X}U", c as u32).unwrap();
    }
    encoded
}

fn postscript_component(name: &str) -> String {
    ascii_component(name, |c| c.is_ascii_graphic() && !"[](){}<>/%".contains(c))
}

fn postscript_name(family: &str, style: &str) -> String {
    // ID 6 is at most 63 ASCII bytes; reserve room for the style to distinguish faces.
    let style = postscript_component(style);
    let style = &style[..style.len().min(61)];
    let family = &family[..family.len().min(62 - style.len())];
    format!("{family}-{style}")
}

fn cff_ascii_name(display: &str, fallback: &str) -> String {
    if display.bytes().all(|c| c == b' ' || c.is_ascii_graphic()) {
        display.to_owned()
    } else {
        fallback.to_owned()
    }
}

fn append_unique_id_suffix(orig: &str, suffix: &str) -> String {
    if orig.is_empty() || suffix.is_empty() || orig.ends_with(';') || suffix.starts_with(';') {
        format!("{orig}{suffix}")
    } else {
        format!("{orig};{suffix}")
    }
}

fn variation_ps_prefix(family: &str, is_italic: bool) -> String {
    let mut prefix = ascii_component(family, |c| c.is_ascii_alphanumeric());
    if is_italic {
        prefix.truncate(prefix.len().min(63 - "Italic".len()));
        prefix.push_str("Italic");
    } else {
        prefix.truncate(prefix.len().min(63));
    }
    prefix
}
