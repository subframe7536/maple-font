declare module '*/wasm/maple_font_wasm.js' {
  export interface WasmPatchResult {
    readonly bytes: Uint8Array
    readonly warnings_json: string
    free(): void
  }

  export default function init(
    module_or_path?: RequestInfo | URL | Response | BufferSource | WebAssembly.Module,
  ): Promise<unknown>
  export function version(): string
  export function inspect_font(font_bytes: Uint8Array): string
  export function patch_font(font_bytes: Uint8Array, config_json: string): WasmPatchResult
}
