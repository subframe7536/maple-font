import { unzipSync, zipSync, type Zippable } from 'fflate'

import initWasm, { patch_font, version } from '../wasm/maple_font_wasm.js'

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

type WorkerMessage =
  | {
      id: number
      type: 'progress'
      stage: 'loading' | 'patching' | 'packaging'
      percent: number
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
      message: string
    }

let wasmReadyPromise: Promise<string> | null = null

function ensureWasm(): Promise<string> {
  if (!wasmReadyPromise) {
    const promise = initWasm()
      .then(() => version())
      .catch((error: unknown) => {
        wasmReadyPromise = null
        throw error
      })
    wasmReadyPromise = promise
    return promise
  }
  return wasmReadyPromise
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

function parseWarnings(raw: string): string[] {
  try {
    const parsed = JSON.parse(raw) as unknown
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string') : []
  } catch {
    return []
  }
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
  post({
    id: req.id,
    type: 'progress',
    stage: 'loading',
    percent: 45,
    message: 'Initializing fontoxide WASM module…',
  })
  const wasmVersion = await ensureWasm()

  if (req.kind === 'font') {
    post({
      id: req.id,
      type: 'progress',
      stage: 'patching',
      percent: 65,
      message: `Patching ${req.filename} (v${wasmVersion})…`,
    })
    const patched = patch_font(req.bytes, req.patchConfigJson)
    try {
      const outBytes = patched.bytes
      const warnings = parseWarnings(patched.warnings_json)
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
        [outBytes.buffer],
      )
    } finally {
      patched.free()
    }
    return
  }

  post({
    id: req.id,
    type: 'progress',
    stage: 'patching',
    percent: 55,
    message: 'Extracting release archive…',
  })
  const entries = unzipSync(req.bytes)
  const names = Object.keys(entries)
  const fontNames = names.filter(
    (name) => FONT_EXT_RE.test(name) && !shouldSkipItalic(name, req.includeItalic),
  )
  if (fontNames.length === 0) {
    throw new Error('No patchable font files (.ttf, .otf, .woff2) found inside the archive.')
  }

  const outputEntries: Zippable = {}
  const uniqueWarnings = new Set<string>()
  const encoder = new TextEncoder()

  // Preserve non-font files (OFL license, README, etc.) and replace build-config.json.
  for (const name of names) {
    const data = entries[name]
    if (!data) continue
    if (name.endsWith('build-config.json') || name.endsWith('config.json')) {
      outputEntries[name] = encoder.encode(req.buildConfigJson)
    } else if (!FONT_EXT_RE.test(name)) {
      outputEntries[name] = data
    }
  }
  if (!names.some((name) => name.endsWith('build-config.json') || name.endsWith('config.json'))) {
    outputEntries['build-config.json'] = encoder.encode(req.buildConfigJson)
  }

  for (let i = 0; i < fontNames.length; i++) {
    const entryName = fontNames[i]
    if (!entryName) continue
    const rawFont = entries[entryName]
    if (!rawFont) continue

    const progress = 58 + Math.round(((i + 0.5) / fontNames.length) * 32)
    post({
      id: req.id,
      type: 'progress',
      stage: 'patching',
      percent: progress,
      message: `Patching ${entryName} (${i + 1}/${fontNames.length})…`,
    })

    const patched = patch_font(rawFont, req.patchConfigJson)
    try {
      const outBytes = patched.bytes
      for (const w of parseWarnings(patched.warnings_json)) {
        uniqueWarnings.add(w)
      }
      const renamed = renameFontEntry(entryName, req.baseFamily, req.outputBaseName)
      // Store already-compressed WOFF2 entries without re-deflating.
      outputEntries[renamed] = /\.woff2$/i.test(renamed) ? [outBytes, { level: 0 }] : outBytes
    } finally {
      patched.free()
    }
  }

  post({
    id: req.id,
    type: 'progress',
    stage: 'packaging',
    percent: 94,
    message: `Packaging ${req.outputArchiveName}…`,
  })
  const zipBytes = zipSync(outputEntries, { level: 6 })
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
    [zipBytes.buffer],
  )
}

self.addEventListener('message', (event: MessageEvent<PatchArchiveRequest>) => {
  const req = event.data
  handleRequest(req).catch((error: unknown) => {
    post({
      id: req.id,
      type: 'error',
      message: error instanceof Error ? error.message : String(error),
    })
  })
})
