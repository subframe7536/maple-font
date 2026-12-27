use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use maple_font_core::cjk::{
    CjkTransformConfig, InstanceSpec, SourceMasterTransform,
    change_glyph_width_or_scale as core_change_cjk_width_or_scale,
    convert_cff_fonts_to_glyf as core_convert_cff,
    instantiate_cff2_masters_to_glyf_files as core_instantiate_cff2_masters_to_glyf_files,
    instantiate_variable_font as core_instantiate,
    instantiate_variable_font_batch as core_instantiate_batch,
    instantiate_variable_font_batch_to_files as core_instantiate_batch_to_files,
    merge_masters_into_vf as core_merge_masters_into_vf,
    merge_masters_into_vf_files as core_merge_masters_into_vf_files,
    merge_ttfonts as core_merge_ttfonts, merge_ttfonts_files as core_merge_ttfonts_files,
    merge_vf as core_merge_vf, merge_vf_files as core_merge_vf_files,
    remove_overlaps_font as core_remove_overlaps,
};
use maple_font_core::{
    PatchConfig, VERSION, inspect_font as core_inspect, patch_font as core_patch,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

#[pyfunction]
fn version() -> &'static str {
    VERSION
}

#[pyfunction]
fn inspect_font(py: Python<'_>, font_bytes: &[u8]) -> PyResult<String> {
    let info = py
        .detach(|| core_inspect(font_bytes))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    serde_json::to_string(&info).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
fn patch_font<'py>(
    py: Python<'py>,
    font_bytes: &[u8],
    config_json: &str,
) -> PyResult<(Bound<'py, PyBytes>, Vec<String>)> {
    let config: PatchConfig = serde_json::from_str(config_json)
        .map_err(|e| PyValueError::new_err(format!("invalid patch config: {e}")))?;
    let result = py
        .detach(|| core_patch(font_bytes, &config))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((PyBytes::new(py, &result.bytes), result.warnings))
}

#[pyfunction]
#[pyo3(signature = (base_bytes, extra_bytes, remove_extra_overlaps=false))]
fn merge_ttfonts<'py>(
    py: Python<'py>,
    base_bytes: &[u8],
    extra_bytes: &[u8],
    remove_extra_overlaps: bool,
) -> PyResult<(Bound<'py, PyBytes>, Vec<String>, usize)> {
    let result = py
        .detach(|| core_merge_ttfonts(base_bytes, extra_bytes, remove_extra_overlaps))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        PyBytes::new(py, &result.bytes),
        result.added_glyphs,
        result.added_codepoints,
    ))
}

#[pyfunction]
#[pyo3(signature = (base_path, extra_path, remove_extra_overlaps=false, transform_json=None, output_path=None))]
fn merge_ttfonts_files<'py>(
    py: Python<'py>,
    base_path: &str,
    extra_path: &str,
    remove_extra_overlaps: bool,
    transform_json: Option<&str>,
    output_path: Option<&str>,
) -> PyResult<(Option<Bound<'py, PyBytes>>, Vec<String>, usize)> {
    let transform: Option<CjkTransformConfig> = match transform_json {
        Some(raw) => Some(
            serde_json::from_str(raw)
                .map_err(|e| PyValueError::new_err(format!("invalid CJK transform config: {e}")))?,
        ),
        None => None,
    };
    let result = py
        .detach(|| {
            core_merge_ttfonts_files(
                Path::new(base_path),
                Path::new(extra_path),
                remove_extra_overlaps,
                transform.as_ref(),
                output_path.map(Path::new),
            )
        })
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        result.bytes.map(|b| PyBytes::new(py, &b)),
        result.added_glyphs,
        result.added_codepoints,
    ))
}

#[pyfunction]
#[pyo3(signature = (font_bytes, glyph_names=None, remove_hinting=true, ignore_errors=false))]
fn remove_overlaps<'py>(
    py: Python<'py>,
    font_bytes: &[u8],
    glyph_names: Option<Vec<String>>,
    remove_hinting: bool,
    ignore_errors: bool,
) -> PyResult<Bound<'py, PyBytes>> {
    let out = py
        .detach(|| core_remove_overlaps(font_bytes, glyph_names, remove_hinting, ignore_errors))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyBytes::new(py, &out))
}

#[pyfunction]
#[pyo3(signature = (font_bytes, axes, optimize=true, make_static=true, update_font_names=false, downgrade_cff2=false, remove_overlaps=false, target_upem=None, drop_tables=None, transform_json=None))]
#[allow(clippy::too_many_arguments)]
fn instantiate_variable_font<'py>(
    py: Python<'py>,
    font_bytes: &[u8],
    axes: BTreeMap<String, f64>,
    optimize: bool,
    make_static: bool,
    update_font_names: bool,
    downgrade_cff2: bool,
    remove_overlaps: bool,
    target_upem: Option<u16>,
    drop_tables: Option<Vec<String>>,
    transform_json: Option<&str>,
) -> PyResult<Bound<'py, PyBytes>> {
    let transform: Option<SourceMasterTransform> = match transform_json {
        Some(raw) => Some(
            serde_json::from_str(raw)
                .map_err(|e| PyValueError::new_err(format!("invalid source transform: {e}")))?,
        ),
        None => None,
    };
    let spec = InstanceSpec {
        axes,
        optimize,
        make_static,
        update_font_names,
        downgrade_cff2,
        remove_overlaps,
        target_upem,
        drop_tables: drop_tables.unwrap_or_default(),
        transform,
    };
    let out = py
        .detach(|| core_instantiate(font_bytes, &spec))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyBytes::new(py, &out))
}

#[pyfunction]
fn instantiate_variable_font_batch<'py>(
    py: Python<'py>,
    font_bytes: &[u8],
    specs_json: &str,
) -> PyResult<Vec<Bound<'py, PyBytes>>> {
    let specs: Vec<InstanceSpec> = serde_json::from_str(specs_json)
        .map_err(|e| PyValueError::new_err(format!("invalid instance specs: {e}")))?;
    let outputs = py
        .detach(|| core_instantiate_batch(font_bytes, &specs))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(outputs.into_iter().map(|b| PyBytes::new(py, &b)).collect())
}

#[pyfunction]
fn instantiate_variable_font_batch_to_files(
    py: Python<'_>,
    input_path: &str,
    specs_json: &str,
    output_paths: Vec<String>,
) -> PyResult<()> {
    let specs: Vec<InstanceSpec> = serde_json::from_str(specs_json)
        .map_err(|e| PyValueError::new_err(format!("invalid instance specs: {e}")))?;
    let paths: Vec<PathBuf> = output_paths.into_iter().map(PathBuf::from).collect();
    py.detach(|| core_instantiate_batch_to_files(Path::new(input_path), &specs, &paths))
        .map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
#[pyo3(signature = (input_path, master_axes, output_paths, target_upem=None, transform_json=None))]
fn instantiate_cff2_masters_to_glyf_files(
    py: Python<'_>,
    input_path: &str,
    master_axes: Vec<BTreeMap<String, f64>>,
    output_paths: Vec<String>,
    target_upem: Option<u16>,
    transform_json: Option<&str>,
) -> PyResult<()> {
    let transform: Option<SourceMasterTransform> = match transform_json {
        Some(raw) => Some(
            serde_json::from_str(raw)
                .map_err(|e| PyValueError::new_err(format!("invalid source transform: {e}")))?,
        ),
        None => None,
    };
    let paths: Vec<PathBuf> = output_paths.into_iter().map(PathBuf::from).collect();
    py.detach(|| {
        core_instantiate_cff2_masters_to_glyf_files(
            Path::new(input_path),
            &master_axes,
            &paths,
            target_upem,
            transform.as_ref(),
        )
    })
    .map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
fn merge_vf<'py>(
    py: Python<'py>,
    base_bytes: &[u8],
    extra_bytes: &[u8],
) -> PyResult<(Bound<'py, PyBytes>, Vec<String>, usize)> {
    let result = py
        .detach(|| core_merge_vf(base_bytes, extra_bytes))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        PyBytes::new(py, &result.bytes),
        result.added_glyphs,
        result.added_codepoints,
    ))
}

#[pyfunction]
#[pyo3(signature = (base_bytes, min_bytes, regular_bytes, max_bytes, axis_tag="wght"))]
fn merge_masters_into_vf<'py>(
    py: Python<'py>,
    base_bytes: &[u8],
    min_bytes: &[u8],
    regular_bytes: &[u8],
    max_bytes: &[u8],
    axis_tag: &str,
) -> PyResult<(Bound<'py, PyBytes>, Vec<String>, usize)> {
    let result = py
        .detach(|| {
            core_merge_masters_into_vf(base_bytes, min_bytes, regular_bytes, max_bytes, axis_tag)
        })
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        PyBytes::new(py, &result.bytes),
        result.added_glyphs,
        result.added_codepoints,
    ))
}

#[pyfunction]
#[pyo3(signature = (base_path, extra_path, output_path=None, align_cjk_wght_axis=false))]
fn merge_vf_files<'py>(
    py: Python<'py>,
    base_path: &str,
    extra_path: &str,
    output_path: Option<&str>,
    align_cjk_wght_axis: bool,
) -> PyResult<(Option<Bound<'py, PyBytes>>, Vec<String>, usize)> {
    let result = py
        .detach(|| {
            core_merge_vf_files(
                Path::new(base_path),
                Path::new(extra_path),
                output_path.map(Path::new),
                align_cjk_wght_axis,
            )
        })
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        result.bytes.map(|b| PyBytes::new(py, &b)),
        result.added_glyphs,
        result.added_codepoints,
    ))
}

#[pyfunction]
#[pyo3(signature = (base_path, min_path, regular_path, max_path, axis_tag="wght", output_path=None))]
fn merge_masters_into_vf_files<'py>(
    py: Python<'py>,
    base_path: &str,
    min_path: &str,
    regular_path: &str,
    max_path: &str,
    axis_tag: &str,
    output_path: Option<&str>,
) -> PyResult<(Option<Bound<'py, PyBytes>>, Vec<String>, usize)> {
    let result = py
        .detach(|| {
            core_merge_masters_into_vf_files(
                Path::new(base_path),
                Path::new(min_path),
                Path::new(regular_path),
                Path::new(max_path),
                axis_tag,
                output_path.map(Path::new),
            )
        })
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok((
        result.bytes.map(|b| PyBytes::new(py, &b)),
        result.added_glyphs,
        result.added_codepoints,
    ))
}

#[pyfunction]
fn convert_cff_fonts_to_glyf<'py>(
    py: Python<'py>,
    font_bytes_list: Vec<Vec<u8>>,
) -> PyResult<Vec<Bound<'py, PyBytes>>> {
    let outputs = py
        .detach(|| core_convert_cff(&font_bytes_list))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(outputs.into_iter().map(|b| PyBytes::new(py, &b)).collect())
}

#[pyfunction]
fn change_glyph_width_or_scale<'py>(
    py: Python<'py>,
    font_bytes: &[u8],
    config_json: &str,
) -> PyResult<Bound<'py, PyBytes>> {
    let config: CjkTransformConfig = serde_json::from_str(config_json)
        .map_err(|e| PyValueError::new_err(format!("invalid CJK transform config: {e}")))?;
    let out = py
        .detach(|| core_change_cjk_width_or_scale(font_bytes, &config))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyBytes::new(py, &out))
}

#[pymodule]
fn maple_font_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(inspect_font, m)?)?;
    m.add_function(wrap_pyfunction!(patch_font, m)?)?;
    m.add_function(wrap_pyfunction!(merge_ttfonts, m)?)?;
    m.add_function(wrap_pyfunction!(merge_ttfonts_files, m)?)?;
    m.add_function(wrap_pyfunction!(merge_vf, m)?)?;
    m.add_function(wrap_pyfunction!(merge_vf_files, m)?)?;
    m.add_function(wrap_pyfunction!(merge_masters_into_vf, m)?)?;
    m.add_function(wrap_pyfunction!(merge_masters_into_vf_files, m)?)?;
    m.add_function(wrap_pyfunction!(convert_cff_fonts_to_glyf, m)?)?;
    m.add_function(wrap_pyfunction!(change_glyph_width_or_scale, m)?)?;
    m.add_function(wrap_pyfunction!(remove_overlaps, m)?)?;
    m.add_function(wrap_pyfunction!(instantiate_variable_font, m)?)?;
    m.add_function(wrap_pyfunction!(instantiate_variable_font_batch, m)?)?;
    m.add_function(wrap_pyfunction!(
        instantiate_variable_font_batch_to_files,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(instantiate_cff2_masters_to_glyf_files, m)?)?;
    Ok(())
}
