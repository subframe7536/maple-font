use std::collections::BTreeMap;

use fontoxide_ttlib::ot::types::AxisValue;
use fontoxide_ttlib::tables::{Avar, Fvar, Name, Os2, Stat};
use fontoxide_ttlib::{Font, Tag};

use crate::PatchError;
use crate::config::PatchConfig;
use crate::patch::read_win_name;

pub const WEIGHT_NAMES_ORDERED: [&str; 8] = [
    "thin",
    "extralight",
    "light",
    "regular",
    "medium",
    "semibold",
    "bold",
    "extrabold",
];

pub fn default_weight_mapping() -> BTreeMap<String, u16> {
    WEIGHT_NAMES_ORDERED
        .iter()
        .enumerate()
        .map(|(i, &name)| (name.to_string(), ((i + 1) * 100) as u16))
        .collect()
}

/// Normalize and validate a custom `weight_mapping` against Maple's rules
/// (`scripts/font_ops/designspace.py`).
pub fn resolve_weight_mapping(
    overrides: &BTreeMap<String, u16>,
) -> Result<BTreeMap<String, u16>, String> {
    let mut resolved = default_weight_mapping();
    for (raw_key, &value) in overrides {
        let key = raw_key.trim().to_ascii_lowercase().replace(' ', "");
        if !resolved.contains_key(&key) {
            return Err(format!("Unknown weight name in weight_mapping: {raw_key}"));
        }
        resolved.insert(key, value);
    }

    if resolved["thin"] != 100 {
        return Err("Font weight of 'thin' must be 100".into());
    }
    if resolved["extrabold"] != 800 {
        return Err("Font weight of 'extrabold' must be 800".into());
    }

    let mut prev = 0u16;
    for name in WEIGHT_NAMES_ORDERED {
        let current = resolved[name];
        if current <= prev {
            return Err(
                "weight_mapping values must be unique and strictly increase from Thin to ExtraBold"
                    .into(),
            );
        }
        prev = current;
    }
    Ok(resolved)
}

/// Apply custom `weight_mapping` to a compiled static or variable font.
///
/// - Static fonts: updates `OS/2.usWeightClass` (call before `legacy_thin_weight_class`).
/// - Variable fonts: updates `OS/2.usWeightClass` (to `regular`), `fvar` `wght`
///   default and named instance coordinates, `STAT` `wght` axis values, and
///   composes the new user→design mapping into `avar` so existing `gvar`
///   interpolation stays visually identical.
pub fn apply_weight_mapping(font: &mut Font, config: &PatchConfig) -> Result<(), PatchError> {
    if config.weight_mapping.is_empty() {
        return Ok(());
    }
    let mapping =
        resolve_weight_mapping(&config.weight_mapping).map_err(PatchError::InvalidConfig)?;

    let is_variable = font.has::<Fvar>();
    if is_variable {
        apply_variable_weight_mapping(font, &mapping)?;
    } else {
        apply_static_weight_mapping(font, &mapping)?;
    }
    Ok(())
}

fn apply_static_weight_mapping(
    font: &mut Font,
    mapping: &BTreeMap<String, u16>,
) -> Result<(), PatchError> {
    let weight_key = detect_static_weight_key(font)?;
    if let Some(key) = weight_key
        && let Some(&weight_class) = mapping.get(&key)
        && let Some(os2) = font.get::<Os2>()?
    {
        os2.us_weight_class = weight_class;
    }
    Ok(())
}

pub(super) fn detect_static_weight_key(font: &mut Font) -> Result<Option<String>, PatchError> {
    let Some(name) = font.get::<Name>()? else {
        return Ok(None);
    };
    let ps = read_win_name(name, 6);
    let preferred = read_win_name(name, 17);
    let subfamily = read_win_name(name, 2);

    let style = ps
        .as_deref()
        .and_then(|s| s.rsplit_once('-').map(|(_, tail)| tail))
        .or(preferred.as_deref())
        .or(subfamily.as_deref());
    Ok(style.map(style_to_weight_key))
}

fn style_to_weight_key(style: &str) -> String {
    let compact = style.replace(' ', "");
    let base = compact.strip_suffix("Italic").unwrap_or(&compact);
    if base.is_empty() {
        "regular".to_string()
    } else {
        base.to_ascii_lowercase()
    }
}

fn normalize_coord(value: f64, min: f64, default: f64, max: f64) -> f64 {
    if value == default {
        0.0
    } else if value < default {
        if default == min {
            0.0
        } else {
            ((value - default) / (default - min)).clamp(-1.0, 0.0)
        }
    } else if max == default {
        0.0
    } else {
        ((value - default) / (max - default)).clamp(0.0, 1.0)
    }
}

fn eval_segment_map(segments: &[(f64, f64)], x: f64) -> f64 {
    if segments.is_empty() {
        return x;
    }
    if x <= segments[0].0 {
        return segments[0].1;
    }
    for pair in segments.windows(2) {
        let (x0, y0) = pair[0];
        let (x1, y1) = pair[1];
        if x <= x1 {
            if (x1 - x0).abs() < f64::EPSILON {
                return y1;
            }
            let t = (x - x0) / (x1 - x0);
            return y0 + t * (y1 - y0);
        }
    }
    segments[segments.len() - 1].1
}

/// Build a composed `avar` segment map for `wght` mapping new normalized user
/// coordinates -> existing design normalized coordinates.
pub fn compose_wght_avar_segments(
    old_min: f64,
    old_default: f64,
    old_max: f64,
    existing_avar: &[(f64, f64)],
    mapping: &BTreeMap<String, u16>,
) -> Vec<(f64, f64)> {
    let mut old = default_weight_mapping()
        .into_iter()
        .map(|(k, v)| (k, f64::from(v)))
        .collect::<BTreeMap<_, _>>();
    old.insert("thin".into(), old_min);
    old.insert("regular".into(), old_default);
    old.insert("extrabold".into(), old_max);
    compose_segments(&weight_pairs(&old, mapping), existing_avar)
}

fn weight_pairs(old: &BTreeMap<String, f64>, mapping: &BTreeMap<String, u16>) -> Vec<(f64, f64)> {
    WEIGHT_NAMES_ORDERED
        .iter()
        .map(|&name| (old[name], f64::from(mapping[name])))
        .collect()
}

fn compose_segments(pairs: &[(f64, f64)], existing_avar: &[(f64, f64)]) -> Vec<(f64, f64)> {
    // Normalize the old and new user knots on the same grid used by avar.
    let knots: Vec<_> = pairs
        .iter()
        .map(|&(old, new)| {
            (
                round_f2dot14(normalize_coord(old, pairs[0].0, pairs[3].0, pairs[7].0)),
                round_f2dot14(normalize_coord(new, pairs[0].1, pairs[3].1, pairs[7].1)),
            )
        })
        .collect();
    let mut segments: Vec<_> = knots
        .iter()
        .map(|&(old, new)| (new, round_f2dot14(eval_segment_map(existing_avar, old))))
        .collect();
    // Pull back all intermediate design breakpoints, including those between named instances.
    segments.extend(
        existing_avar
            .iter()
            .map(|&(x, y)| (round_f2dot14(eval_segment_map(&knots, x)), y)),
    );
    segments.sort_by(|a, b| a.0.total_cmp(&b.0));
    segments.dedup_by(|a, b| a.0 == b.0);
    segments
}

fn round_f2dot14(value: f64) -> f64 {
    (value * 16384.0).round() / 16384.0
}

fn apply_variable_weight_mapping(
    font: &mut Font,
    mapping: &BTreeMap<String, u16>,
) -> Result<(), PatchError> {
    let wght_tag = Tag::new(b"wght");
    let new_default = mapping["regular"] as f64;

    // Collect `fvar` axis metadata and remap named instance coordinates.
    let (old_min, old_default, old_max, axis_tags, instance_name_ids) = {
        let Some(fvar) = font.get::<Fvar>()? else {
            return Ok(());
        };
        let Some(wght_axis) = fvar.axes.iter().find(|a| a.tag() == wght_tag) else {
            return Ok(());
        };
        let axis_bounds = (
            wght_axis.min_value,
            wght_axis.default_value,
            wght_axis.max_value,
        );
        let tags: Vec<Tag> = fvar.axes.iter().map(|a| a.tag()).collect();
        let name_ids: Vec<u16> = fvar.instances.iter().map(|i| i.subfamily_name_id).collect();
        (axis_bounds.0, axis_bounds.1, axis_bounds.2, tags, name_ids)
    };

    // Map each instance subfamily name ID to its canonical weight key.
    let instance_weight_keys: Vec<Option<String>> = {
        let name_table = font.get::<Name>()?;
        instance_name_ids
            .iter()
            .map(|&id| {
                name_table
                    .as_deref()
                    .and_then(|n| read_win_name(n, id))
                    .map(|s| style_to_weight_key(&s))
            })
            .collect()
    };

    // STAT can retain the current user coordinates after named instances
    // have been stripped. Prefer fvar when the two tables disagree.
    let stat = stat_weights(font, wght_tag)?;
    let mut old = BTreeMap::new();
    let fvar = font.require::<Fvar>()?;
    for (instance, key) in fvar.instances.iter().zip(&instance_weight_keys) {
        if let (Some(key), Some(&coord)) = (key, instance.coordinates.get(&wght_tag)) {
            old.insert(key.clone(), coord);
        }
    }
    old.insert("thin".into(), old_min);
    old.insert("regular".into(), old_default);
    old.insert("extrabold".into(), old_max);
    if let Some(stat) = &stat {
        for (key, coord) in stat.records.values() {
            old.entry(key.clone()).or_insert(*coord);
        }
    }
    for (key, canonical) in default_weight_mapping() {
        if !old.contains_key(&key) {
            if mapping[&key] != canonical {
                return Err(PatchError::InvalidConfig(format!(
                    "cannot remap {key} without a source coordinate in fvar or STAT"
                )));
            }
            old.insert(key, f64::from(canonical));
        }
    }
    let pairs = weight_pairs(&old, mapping);
    if old_min != 100.0 || old_max != 800.0 || pairs.windows(2).any(|p| p[0].0 >= p[1].0) {
        return Err(PatchError::InvalidConfig(
            "expected increasing Maple weights from 100 to 800".into(),
        ));
    }
    if let Some(axis) = fvar.axes.iter_mut().find(|a| a.tag() == wght_tag) {
        axis.default_value = new_default;
    }
    for (instance, key) in fvar.instances.iter_mut().zip(instance_weight_keys) {
        if let Some(&weight) = key.as_ref().and_then(|key| mapping.get(key))
            && let Some(coord) = instance.coordinates.get_mut(&wght_tag)
        {
            *coord = f64::from(weight);
        }
    }

    // Update `avar` segment map so `wght` visually interpolates identically to before.
    let existing_segments: Vec<(f64, f64)> = match font.get::<Avar>()? {
        Some(avar) => avar.segments.get(&wght_tag).cloned().unwrap_or_default(),
        None => Vec::new(),
    };
    let composed = compose_segments(&pairs, &existing_segments);
    if let Some(avar) = font.get::<Avar>()? {
        avar.segments.insert(wght_tag, composed);
    } else {
        let mut avar = Avar {
            major_version: 1,
            minor_version: 0,
            segments: BTreeMap::new(),
            table: fontoxide_ttlib::ot::types::Avar::default(),
        };
        for tag in axis_tags {
            let seg = if tag == wght_tag {
                composed.clone()
            } else {
                vec![(-1.0, -1.0), (0.0, 0.0), (1.0, 1.0)]
            };
            avar.segments.insert(tag, seg);
        }
        font.insert(Box::new(avar));
    }

    // Update `STAT` `wght` axis values (matching by `ValueNameID` first, then old coordinate).
    if let Some(stat) = stat {
        update_stat_weight_values(font, stat, mapping, &pairs)?;
    }

    if let Some(os2) = font.get::<Os2>()? {
        os2.us_weight_class = mapping["regular"];
    }
    Ok(())
}

struct StatWeights {
    axis_index: u16,
    records: BTreeMap<u16, (String, f64)>,
}

fn stat_weights(font: &mut Font, tag: Tag) -> Result<Option<StatWeights>, PatchError> {
    let Some(stat) = font.get::<Stat>()? else {
        return Ok(None);
    };
    let Some(index) = stat
        .design_axis_record
        .as_ref()
        .and_then(|records| records.axis.iter().position(|axis| axis.axis_tag == tag))
    else {
        return Ok(None);
    };
    let axis_index = index as u16;
    let coordinates: Vec<_> = stat
        .axis_value_array
        .iter()
        .flat_map(|arr| arr.axis_value.iter().flatten())
        .filter_map(|av| match av.as_ref() {
            AxisValue::Format1(v) if v.axis_index == axis_index => Some((v.value_name_id, v.value)),
            AxisValue::Format2(v) if v.axis_index == axis_index => {
                Some((v.value_name_id, v.nominal_value))
            }
            AxisValue::Format3(v) if v.axis_index == axis_index => Some((v.value_name_id, v.value)),
            _ => None,
        })
        .collect();
    let mut records = BTreeMap::new();
    if let Some(name) = font.get::<Name>()? {
        for (id, value) in coordinates {
            if id != 0
                && let Some(label) = read_win_name(name, id)
            {
                records.insert(id, (style_to_weight_key(&label), value));
            }
        }
    }
    Ok(Some(StatWeights {
        axis_index,
        records,
    }))
}

fn update_stat_weight_values(
    font: &mut Font,
    stat_weights: StatWeights,
    mapping: &BTreeMap<String, u16>,
    pairs: &[(f64, f64)],
) -> Result<(), PatchError> {
    let remap = |value: f64| {
        if value < pairs[0].0 || value > pairs[7].0 {
            value
        } else {
            eval_segment_map(pairs, value)
        }
    };
    let wght_axis_index = stat_weights.axis_index;
    let by_name = |id: &u16| {
        stat_weights
            .records
            .get(id)
            .and_then(|(key, _)| mapping.get(key))
            .map(|&w| f64::from(w))
    };

    if let Some(stat) = font.get::<Stat>()?
        && let Some(arr) = stat.table.axis_value_array.as_mut()
    {
        for av in arr.axis_value.iter_mut().flatten() {
            match av.as_mut() {
                AxisValue::Format1(v) if v.axis_index == wght_axis_index => {
                    v.value = by_name(&v.value_name_id).unwrap_or_else(|| remap(v.value));
                }
                AxisValue::Format2(v) if v.axis_index == wght_axis_index => {
                    v.nominal_value =
                        by_name(&v.value_name_id).unwrap_or_else(|| remap(v.nominal_value));
                    v.range_min_value = remap(v.range_min_value);
                    v.range_max_value = remap(v.range_max_value);
                }
                AxisValue::Format3(v) if v.axis_index == wght_axis_index => {
                    v.value = by_name(&v.value_name_id).unwrap_or_else(|| remap(v.value));
                    v.linked_value = remap(v.linked_value);
                }
                AxisValue::Format4(v) => {
                    for rec in &mut v.axis_value_record {
                        if rec.axis_index == wght_axis_index {
                            rec.value = remap(rec.value);
                        }
                    }
                }
                _ => {}
            }
        }
    }
    Ok(())
}
