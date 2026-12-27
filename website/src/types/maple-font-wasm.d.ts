declare module '*/wasm/*.wasm?init' {
  export default function init(
    importObject?: WebAssembly.Imports,
  ): Promise<WebAssembly.Instance>
}
