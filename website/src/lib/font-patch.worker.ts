import { unzipSync, zipSync, type Zippable } from 'fflate'

import initCoreWasm from '../wasm/maple_font_wasm.wasm?init'
import initWoff2Wasm from '../wasm/maple_font_wasm_woff2.wasm?init'

const FONT_EXT_RE = /\.(ttf|otf|woff2)$/i

interface PatchArchiveRequest {
  id: number
  kind: 'zip' | 'font'
  filename: string
  bytes: Uint8Array
  patchConfigJson: string
  buildConfigJson: string
  baseFamily: string
  outputBaseName: string
  outputArchiveName: string
  includeItalic: boolean
}

type WorkerErrorKind = 'invalid-zip' | 'invalid-file' | 'patch' | 'package'

class WorkerCodedError extends Error {
  readonly kind: WorkerErrorKind

  constructor(kind: WorkerErrorKind, message: string) {
    super(message)
    this.kind = kind
  }
}

type WorkerMessage =
  | {
      id: number
      type: 'progress'
      stage: 'loading' | 'patching' | 'packaging'
      percent: number | null
      currentFile?: string
      fileIndex?: number
      fileCount?: number
      message: string
    }
  | {
      id: number
      type: 'done'
      filename: string
      mimeType: string
      bytes: Uint8Array
      warnings: string[]
      patchedFiles: number
    }
  | {
      id: number
      type: 'error'
      kind: WorkerErrorKind
      message: string
    }

interface RawWasmExports extends WebAssembly.Exports {
  memory: WebAssembly.Memory
  alloc(len: number): number
  dealloc(ptr: number, len: number): void
  version_ptr(): number
  version_len(): number
  patch_font(fontPtr: number, fontLen: number, configPtr: number, configLen: number): number
  result_bytes_ptr(handle: number): number
  result_bytes_len(handle: number): number
  result_meta_ptr(handle: number): number
  result_meta_len(handle: number): number
  result_free(handle: number): void
}

interface LoadedWasm {
  exports: RawWasmExports
  version: string
}

interface PatchMeta {
  ok: boolean
  warnings?: unknown
  error?: string
}

const textEncoder = new TextEncoder()
const textDecoder = new TextDecoder()

let coreWasmPromise: Promise<LoadedWasm> | null = null
let woff2WasmPromise: Promise<LoadedWasm> | null = null
let woff2WasmReady = false

function readSlice(memory: WebAssembly.Memory, ptr: number, len: number): Uint8Array {
  const uLen = len >>> 0
  if (uLen === 0) {
    return new Uint8Array(0)
  }
  const start = ptr >>> 0
  return new Uint8Array(memory.buffer).slice(start, start + uLen)
}

function writeBuffer(exports: RawWasmExports, data: Uint8Array): number {
  if (data.byteLength === 0) {
    return 0
  }
  const ptr = exports.alloc(data.byteLength) >>> 0
  // Re-read memory.buffer after alloc in case WASM memory grew.
  new Uint8Array(exports.memory.buffer).set(data, ptr)
  return ptr
}

async function instantiateWasm(withWoff2: boolean): Promise<LoadedWasm> {
  const init = withWoff2 ? initWoff2Wasm : initCoreWasm
  const instance = await init()
  const exports = instance.exports as RawWasmExports
  const verBytes = readSlice(exports.memory, exports.version_ptr(), exports.version_len())
  return { exports, version: textDecoder.decode(verBytes) }
}

function ensureWasm(needsWoff2: boolean): Promise<LoadedWasm> {
  // The WOFF2 build is a strict superset of the core build; reuse it when already loaded.
  if (needsWoff2 || woff2WasmReady) {
    if (!woff2WasmPromise) {
      woff2WasmPromise = instantiateWasm(true)
        .then((loaded) => {
          woff2WasmReady = true
          return loaded
        })
        .catch((error: unknown) => {
          woff2WasmPromise = null
          throw error
        })
    }
    return woff2WasmPromise
  }
  if (!coreWasmPromise) {
    coreWasmPromise = instantiateWasm(false).catch((error: unknown) => {
      coreWasmPromise = null
      throw error
    })
  }
  return coreWasmPromise
}

function runPatchFont(
  exports: RawWasmExports,
  fontBytes: Uint8Array,
  configJson: string,
): { bytes: Uint8Array; warnings: string[] } {
  const cfgBytes = textEncoder.encode(configJson)
  const fontPtr = writeBuffer(exports, fontBytes)
  let cfgPtr = 0
  let handle = 0
  try {
    cfgPtr = writeBuffer(exports, cfgBytes)
    handle = exports.patch_font(fontPtr, fontBytes.byteLength, cfgPtr, cfgBytes.byteLength) >>> 0
    if (handle === 0) {
      throw new Error('fontoxide WASM returned a null result handle.')
    }
    const metaBytes = readSlice(
      exports.memory,
      exports.result_meta_ptr(handle),
      exports.result_meta_len(handle),
    )
    const meta = JSON.parse(textDecoder.decode(metaBytes)) as PatchMeta
    if (!meta.ok) {
      throw new Error(meta.error || 'fontoxide WASM failed to patch font.')
    }
    const outBytes = readSlice(
      exports.memory,
      exports.result_bytes_ptr(handle),
      exports.result_bytes_len(handle),
    )
    const warnings = Array.isArray(meta.warnings)
      ? meta.warnings.filter((item): item is string => typeof item === 'string')
      : []
    return { bytes: outBytes, warnings }
  } finally {
    if (handle !== 0) {
      exports.result_free(handle)
    }
    if (cfgPtr !== 0) {
      exports.dealloc(cfgPtr, cfgBytes.byteLength)
    }
    if (fontPtr !== 0) {
      exports.dealloc(fontPtr, fontBytes.byteLength)
    }
  }
}

function renameFontEntry(path: string, baseFamily: string, outputBaseName: string): string {
  const slashIndex = path.lastIndexOf('/')
  const dir = slashIndex >= 0 ? path.slice(0, slashIndex + 1) : ''
  const file = slashIndex >= 0 ? path.slice(slashIndex + 1) : path
  if (outputBaseName && baseFamily && file.startsWith(baseFamily)) {
    return `${dir}${outputBaseName}${file.slice(baseFamily.length)}`
  }
  return path
}

function shouldSkipItalic(path: string, includeItalic: boolean): boolean {
  if (includeItalic) {
    return false
  }
  const file = path.slice(path.lastIndexOf('/') + 1)
  return /italic/i.test(file)
}

function mimeForFont(filename: string): string {
  const lower = filename.toLowerCase()
  if (lower.endsWith('.woff2')) return 'font/woff2'
  if (lower.endsWith('.otf')) return 'font/otf'
  return 'font/ttf'
}

interface WorkerScopeLike {
  postMessage(message: unknown, transfer?: Transferable[]): void
}

function post(message: WorkerMessage, transfer?: Transferable[]): void {
  const scope = globalThis as unknown as WorkerScopeLike
  if (transfer && transfer.length > 0) {
    scope.postMessage(message, transfer)
  } else {
    scope.postMessage(message)
  }
}

async function handleRequest(req: PatchArchiveRequest): Promise<void> {
  if (req.kind === 'font') {
    const needsWoff2 = /\.woff2$/i.test(req.filename)
    post({
      id: req.id,
      type: 'progress',
      stage: 'loading',
      percent: 45,
      message: needsWoff2
        ? 'Initializing fontoxide WOFF2 WASM module…'
        : 'Initializing fontoxide WASM module…',
    })
    const wasm = await ensureWasm(needsWoff2)

    post({
      id: req.id,
      type: 'progress',
      stage: 'patching',
      percent: 65,
      message: `Patching ${req.filename} (v${wasm.version})…`,
    })
    const { bytes: outBytes, warnings } = runPatchFont(
      wasm.exports,
      req.bytes,
      req.patchConfigJson,
    )
    const outName = renameFontEntry(req.filename, req.baseFamily, req.outputBaseName)
    post(
      {
        id: req.id,
        type: 'done',
        filename: outName,
        mimeType: mimeForFont(outName),
        bytes: outBytes,
        warnings,
        patchedFiles: 1,
      },
      [outBytes.buffer as ArrayBuffer],
    )
    return
  }

  post({
    id: req.id,
    type: 'progress',
    stage: 'loading',
    percent: null,
    currentFile: req.filename,
    message: req.filename,
  })
  let entries: Record<string, Uint8Array>
  try {
    entries = unzipSync(req.bytes)
  } catch (error) {
    throw new WorkerCodedError(
      'invalid-zip',
      error instanceof Error ? error.message : 'Failed to extract ZIP archive.',
    )
  }
  const names = Object.keys(entries)
  const fontNames = names.filter(
    (name) => FONT_EXT_RE.test(name) && !shouldSkipItalic(name, req.includeItalic),
  )
  if (fontNames.length === 0) {
    throw new WorkerCodedError(
      'invalid-file',
      'No patchable font files (.ttf, .otf, .woff2) found inside the archive.',
    )
  }

  const needsWoff2 = fontNames.some((name) => /\.woff2$/i.test(name))
  post({
    id: req.id,
    type: 'progress',
    stage: 'loading',
    percent: 50,
    message: needsWoff2
      ? 'Initializing fontoxide WOFF2 WASM module…'
      : 'Initializing fontoxide WASM module…',
  })
  const wasm = await ensureWasm(needsWoff2)

  const outputEntries: Zippable = {}
  const uniqueWarnings = new Set<string>()

  // Preserve non-font files (OFL license, README, etc.) and replace build-config.json.
  for (const name of names) {
    const data = entries[name]
    if (!data) continue
    if (name.endsWith('build-config.json') || name.endsWith('config.json')) {
      outputEntries[name] = textEncoder.encode(req.buildConfigJson)
    } else if (!FONT_EXT_RE.test(name)) {
      outputEntries[name] = data
    }
  }
  if (!names.some((name) => name.endsWith('build-config.json') || name.endsWith('config.json'))) {
    outputEntries['build-config.json'] = textEncoder.encode(req.buildConfigJson)
  }

  for (let i = 0; i < fontNames.length; i++) {
    const entryName = fontNames[i]
    if (!entryName) continue
    const rawFont = entries[entryName]
    if (!rawFont) continue

    const progress = Math.round((i / fontNames.length) * 100)
    post({
      id: req.id,
      type: 'progress',
      stage: 'patching',
      percent: progress,
      currentFile: entryName,
      fileIndex: i + 1,
      fileCount: fontNames.length,
      message: entryName,
    })

    const { bytes: outBytes, warnings } = runPatchFont(
      wasm.exports,
      rawFont,
      req.patchConfigJson,
    )
    for (const w of warnings) {
      uniqueWarnings.add(w)
    }
    const renamed = renameFontEntry(entryName, req.baseFamily, req.outputBaseName)
    // Store already-compressed WOFF2 entries without re-deflating.
    outputEntries[renamed] = /\.woff2$/i.test(renamed) ? [outBytes, { level: 0 }] : outBytes
  }

  post({
    id: req.id,
    type: 'progress',
    stage: 'packaging',
    percent: null,
    currentFile: req.outputArchiveName,
    message: req.outputArchiveName,
  })
  let zipBytes: Uint8Array
  try {
    zipBytes = zipSync(outputEntries, { level: 6 })
  } catch (error) {
    throw new WorkerCodedError(
      'package',
      error instanceof Error ? error.message : 'Failed to package ZIP archive.',
    )
  }
  post(
    {
      id: req.id,
      type: 'done',
      filename: req.outputArchiveName,
      mimeType: 'application/zip',
      bytes: zipBytes,
      warnings: Array.from(uniqueWarnings),
      patchedFiles: fontNames.length,
    },
    [zipBytes.buffer as ArrayBuffer],
  )
}

self.addEventListener('message', (event: MessageEvent<PatchArchiveRequest>) => {
  const req = event.data
  handleRequest(req).catch((error: unknown) => {
    post({
      id: req.id,
      type: 'error',
      kind: error instanceof WorkerCodedError ? error.kind : 'patch',
      message: error instanceof Error ? error.message : String(error),
    })
  })
})
