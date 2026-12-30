use fontoxide_ttlib::Font;
use fontoxide_ttlib::tables::{Hhea, Os2};

use crate::PatchError;

/// Mirror `scripts/font_ops/metrics.py::calculate_line_height_metrics`.
pub fn calculate_line_height_metrics(factor: f64, metric: (f64, f64)) -> (i16, i16) {
    let (ascent, descent) = scaled_metrics(factor, metric);
    (ascent as i16, descent as i16)
}

fn scaled_metrics(factor: f64, metric: (f64, f64)) -> (f64, f64) {
    let (ascender, descender) = metric;
    let total_height = ascender - descender;
    let ascender_ratio = ascender / total_height;
    let target_total_height = (factor * total_height).round_ties_even();
    let target_ascender = (target_total_height * ascender_ratio).round_ties_even();
    let target_descender = target_ascender - target_total_height;
    (target_ascender, target_descender)
}

/// Mirror `scripts/font_ops/metrics.py::adjust_line_height`.
pub fn adjust_line_height(
    font: &mut Font,
    factor: f64,
    metric: (f64, f64),
) -> Result<(), PatchError> {
    if !font.has::<Hhea>() {
        return Err(PatchError::MissingTable("hhea"));
    }
    if !font.has::<Os2>() {
        return Err(PatchError::MissingTable("OS/2"));
    }
    if !factor.is_finite() || factor <= 0.0 {
        return Err(PatchError::InvalidConfig(format!(
            "line_height must be a positive finite number, got {factor}"
        )));
    }
    let total = metric.0 - metric.1;
    if !total.is_finite() || total <= 0.0 {
        return Err(PatchError::InvalidConfig(
            "baseline vertical metric total height must be positive".into(),
        ));
    }

    let (ascent, descent) = scaled_metrics(factor, metric);
    let range = f64::from(i16::MIN)..=f64::from(i16::MAX);
    if ascent <= descent || !range.contains(&ascent) || !range.contains(&descent) {
        return Err(PatchError::InvalidConfig(
            "line_height produces zero height or out-of-range vertical metrics".into(),
        ));
    }
    let (new_ascender, new_descender) = (ascent as i16, descent as i16);

    if let Some(hhea) = font.get::<Hhea>()? {
        hhea.ascent = new_ascender;
        hhea.descent = new_descender;
    }
    if let Some(os2) = font.get::<Os2>()? {
        os2.s_typo_ascender = new_ascender;
        os2.s_typo_descender = new_descender;
        os2.us_win_ascent = new_ascender.max(0) as u16;
        os2.us_win_descent = new_descender.min(0).unsigned_abs();
    }
    Ok(())
}
