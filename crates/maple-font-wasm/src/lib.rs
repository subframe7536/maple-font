use maple_font_core::{
    PatchConfig, VERSION, inspect_font as core_inspect, patch_font as core_patch,
};
use wasm_bindgen::prelude::*;

#[wasm_bindgen]
pub fn version() -> String {
    VERSION.to_string()
}

#[wasm_bindgen]
pub fn inspect_font(font_bytes: &[u8]) -> Result<String, JsError> {
    let info = core_inspect(font_bytes).map_err(|e| JsError::new(&e.to_string()))?;
    serde_json::to_string(&info).map_err(|e| JsError::new(&e.to_string()))
}

#[wasm_bindgen]
pub struct WasmPatchResult {
    bytes: Vec<u8>,
    warnings: Vec<String>,
}

#[wasm_bindgen]
impl WasmPatchResult {
    #[wasm_bindgen(getter)]
    pub fn bytes(&self) -> Vec<u8> {
        self.bytes.clone()
    }

    #[wasm_bindgen(getter)]
    pub fn warnings_json(&self) -> Result<String, JsError> {
        serde_json::to_string(&self.warnings).map_err(|e| JsError::new(&e.to_string()))
    }
}

#[wasm_bindgen]
pub fn patch_font(font_bytes: &[u8], config_json: &str) -> Result<WasmPatchResult, JsError> {
    let config: PatchConfig =
        serde_json::from_str(config_json).map_err(|e| JsError::new(&e.to_string()))?;
    let result = core_patch(font_bytes, &config).map_err(|e| JsError::new(&e.to_string()))?;
    Ok(WasmPatchResult {
        bytes: result.bytes,
        warnings: result.warnings,
    })
}
