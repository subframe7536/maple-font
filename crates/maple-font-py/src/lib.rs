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

#[pymodule]
fn maple_font_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(inspect_font, m)?)?;
    m.add_function(wrap_pyfunction!(patch_font, m)?)?;
    Ok(())
}
