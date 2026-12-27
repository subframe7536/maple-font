use std::ptr::NonNull;
use std::slice;

use maple_font_core::{
    PatchConfig, VERSION, inspect_font as core_inspect, patch_font as core_patch,
};
use serde_json::json;

/// Opaque result buffer returned across the raw WebAssembly C ABI.
///
/// `meta` is always UTF-8 JSON:
/// - `patch_font` success: `{"ok":true,"warnings":[...]}`
/// - `inspect_font` success: `{"ok":true,"info":{...}}`
/// - failure: `{"ok":false,"error":"..."}`
pub struct WasmResultBuffer {
    bytes: Vec<u8>,
    meta: Vec<u8>,
}

impl WasmResultBuffer {
    fn from_error(message: impl ToString) -> Self {
        let meta = serde_json::to_vec(&json!({
            "ok": false,
            "error": message.to_string(),
        }))
        .unwrap_or_else(|_| br#"{"ok":false,"error":"serialization error"}"#.to_vec());
        Self {
            bytes: Vec::new(),
            meta,
        }
    }

    fn into_raw(self) -> *mut Self {
        Box::into_raw(Box::new(self))
    }
}

/// # Safety
/// The caller must pair every non-zero allocation with `dealloc(ptr, len)`.
#[unsafe(no_mangle)]
pub extern "C" fn alloc(len: usize) -> *mut u8 {
    if len == 0 {
        return NonNull::<u8>::dangling().as_ptr();
    }
    let mut buf = Vec::<u8>::with_capacity(len);
    let ptr = buf.as_mut_ptr();
    std::mem::forget(buf);
    ptr
}

/// # Safety
/// `ptr` must have been returned by `alloc(len)` and not yet freed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn dealloc(ptr: *mut u8, len: usize) {
    if len == 0 || ptr.is_null() {
        return;
    }
    unsafe {
        drop(Vec::from_raw_parts(ptr, 0, len));
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn version_ptr() -> *const u8 {
    VERSION.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn version_len() -> usize {
    VERSION.len()
}

/// # Safety
/// `font_ptr` must be valid for reads of `font_len` bytes when `font_len > 0`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn inspect_font(
    font_ptr: *const u8,
    font_len: usize,
) -> *mut WasmResultBuffer {
    let font_bytes = if font_len == 0 || font_ptr.is_null() {
        &[]
    } else {
        unsafe { slice::from_raw_parts(font_ptr, font_len) }
    };
    let result = match core_inspect(font_bytes) {
        Ok(info) => match serde_json::to_vec(&json!({ "ok": true, "info": info })) {
            Ok(meta) => WasmResultBuffer {
                bytes: Vec::new(),
                meta,
            },
            Err(err) => WasmResultBuffer::from_error(err),
        },
        Err(err) => WasmResultBuffer::from_error(err),
    };
    result.into_raw()
}

/// # Safety
/// `font_ptr` and `config_ptr` must be valid for reads of `font_len` and `config_len` bytes
/// respectively when their lengths are non-zero.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn patch_font(
    font_ptr: *const u8,
    font_len: usize,
    config_ptr: *const u8,
    config_len: usize,
) -> *mut WasmResultBuffer {
    let font_bytes = if font_len == 0 || font_ptr.is_null() {
        &[]
    } else {
        unsafe { slice::from_raw_parts(font_ptr, font_len) }
    };
    let config_bytes = if config_len == 0 || config_ptr.is_null() {
        &[]
    } else {
        unsafe { slice::from_raw_parts(config_ptr, config_len) }
    };
    let config_str = match std::str::from_utf8(config_bytes) {
        Ok(s) => s,
        Err(err) => return WasmResultBuffer::from_error(err).into_raw(),
    };
    let config: PatchConfig = match serde_json::from_str(config_str) {
        Ok(c) => c,
        Err(err) => return WasmResultBuffer::from_error(err).into_raw(),
    };
    let result = match core_patch(font_bytes, &config) {
        Ok(patched) => match serde_json::to_vec(&json!({
            "ok": true,
            "warnings": patched.warnings,
        })) {
            Ok(meta) => WasmResultBuffer {
                bytes: patched.bytes,
                meta,
            },
            Err(err) => WasmResultBuffer::from_error(err),
        },
        Err(err) => WasmResultBuffer::from_error(err),
    };
    result.into_raw()
}

/// # Safety
/// `handle` must be a valid non-null pointer returned by `inspect_font` or `patch_font`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn result_bytes_ptr(handle: *const WasmResultBuffer) -> *const u8 {
    if handle.is_null() {
        return std::ptr::null();
    }
    unsafe { (*handle).bytes.as_ptr() }
}

/// # Safety
/// `handle` must be a valid non-null pointer returned by `inspect_font` or `patch_font`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn result_bytes_len(handle: *const WasmResultBuffer) -> usize {
    if handle.is_null() {
        return 0;
    }
    unsafe { (*handle).bytes.len() }
}

/// # Safety
/// `handle` must be a valid non-null pointer returned by `inspect_font` or `patch_font`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn result_meta_ptr(handle: *const WasmResultBuffer) -> *const u8 {
    if handle.is_null() {
        return std::ptr::null();
    }
    unsafe { (*handle).meta.as_ptr() }
}

/// # Safety
/// `handle` must be a valid non-null pointer returned by `inspect_font` or `patch_font`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn result_meta_len(handle: *const WasmResultBuffer) -> usize {
    if handle.is_null() {
        return 0;
    }
    unsafe { (*handle).meta.len() }
}

/// # Safety
/// `handle` must be a pointer returned by `inspect_font` or `patch_font` and not yet freed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn result_free(handle: *mut WasmResultBuffer) {
    if handle.is_null() {
        return;
    }
    unsafe {
        drop(Box::from_raw(handle));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read_meta(handle: *mut WasmResultBuffer) -> serde_json::Value {
        let ptr = unsafe { result_meta_ptr(handle) };
        let len = unsafe { result_meta_len(handle) };
        let bytes = unsafe { slice::from_raw_parts(ptr, len) };
        serde_json::from_slice(bytes).expect("meta must be valid JSON")
    }

    #[test]
    fn alloc_dealloc_roundtrip() {
        let empty = alloc(0);
        unsafe { dealloc(empty, 0) };

        let len = 64;
        let ptr = alloc(len);
        assert!(!ptr.is_null());
        unsafe {
            std::ptr::write_bytes(ptr, 0xAB, len);
            dealloc(ptr, len);
        }
    }

    #[test]
    fn version_matches_core() {
        let bytes = unsafe { slice::from_raw_parts(version_ptr(), version_len()) };
        assert_eq!(std::str::from_utf8(bytes).unwrap(), VERSION);
    }

    #[test]
    fn patch_font_reports_invalid_config_json() {
        let cfg = b"{not-json";
        let handle = unsafe { patch_font(std::ptr::null(), 0, cfg.as_ptr(), cfg.len()) };
        let meta = read_meta(handle);
        assert_eq!(meta["ok"], false);
        assert!(meta["error"].as_str().is_some());
        assert_eq!(unsafe { result_bytes_len(handle) }, 0);
        unsafe { result_free(handle) };
    }

    #[test]
    fn inspect_font_reports_invalid_bytes() {
        let bad = b"not-a-font";
        let handle = unsafe { inspect_font(bad.as_ptr(), bad.len()) };
        let meta = read_meta(handle);
        assert_eq!(meta["ok"], false);
        assert!(meta["error"].as_str().is_some());
        unsafe { result_free(handle) };
    }
}
