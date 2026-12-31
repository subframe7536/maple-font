import { downloadReleaseArchive, FontDownloadError, isZipBytes } from './font-downloader'
import {
  buildOutputArchiveFilename,
  type FontBuildArtifact,
  FontBuildError,
  type FontBuildErrorKind,
  type FontBuildOptions,
  type FontBuildProgress,
  type FontProcessor,
  toBuildConfigJson,
  toPatchConfigJson,
} from './font-processor'
import { buildOutputBaseName, DEFAULT_RELEASE_TAG, resolveReleaseArchive } from './release-matrix'

type WorkerResponse =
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
      kind?: FontBuildErrorKind
      message: string
    }

let nextRequestId = 1

function isFontFile(filename: string): boolean {
  return /\.(ttf|otf|woff2)$/i.test(filename)
}

const WASM_FEATURE_PROBES: readonly (readonly number[])[] = [
  // mutable-globals: (module (global (export "a") (mut i32) (i32.const 0)))
  [0, 97, 115, 109, 1, 0, 0, 0, 6, 6, 1, 127, 1, 65, 0, 11, 7, 5, 1, 1, 97, 3, 0],
  // multivalue: (module (type (func (result i32 i32))))
  [0, 97, 115, 109, 1, 0, 0, 0, 1, 6, 1, 96, 0, 2, 127, 127],
  // sign-ext: (module (func (param i32) (result i32) (local.get 0) (i32.extend8_s)))
  [0, 97, 115, 109, 1, 0, 0, 0, 1, 6, 1, 96, 1, 127, 1, 127, 3, 2, 1, 0, 10, 7, 1, 5, 0, 32, 0, 192, 11],
  // nontrapping-float-to-int: (module (func (param f32) (result i32) (local.get 0) (i32.trunc_sat_f32_s)))
  [0, 97, 115, 109, 1, 0, 0, 0, 1, 6, 1, 96, 1, 125, 1, 127, 3, 2, 1, 0, 10, 8, 1, 6, 0, 32, 0, 252, 0, 11],
  // bulk-memory: (module (memory 1) (func (memory.fill (i32.const 0) (i32.const 0) (i32.const 0))))
  [0, 97, 115, 109, 1, 0, 0, 0, 1, 4, 1, 96, 0, 0, 3, 2, 1, 0, 5, 3, 1, 0, 1, 10, 13, 1, 11, 0, 65, 0, 65, 0, 65, 0, 252, 11, 0, 11],
  // reference-types: (module (func (result externref) (ref.null extern)))
  [0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 111, 3, 2, 1, 0, 10, 6, 1, 4, 0, 208, 111, 11],
]

/**
 * Checks whether the current browser supports Web Workers and all WebAssembly
 * features enabled when building `maple-font-wasm` (Chrome/Edge 96+, Firefox 79+, Safari 15+).
 */
export function supportsWasmPatcher(): boolean {
  if (
    typeof WebAssembly !== 'object' ||
    typeof WebAssembly.validate !== 'function' ||
    typeof Worker !== 'function'
  ) {
    return false
  }
  try {
    return WASM_FEATURE_PROBES.every((bytes) => WebAssembly.validate(new Uint8Array(bytes)))
  } catch {
    return false
  }
}

/**
 * Browser-side FontProcessor backed by a lazy Web Worker running the bundled
 * `maple-font-wasm` module. No network call or WASM download occurs until `build()` runs.
 */
export function createWasmFontProcessor(): FontProcessor {
  let worker: Worker | null = null

  const getWorker = (): Worker => {
    if (!worker) {
      // Vite serves dev workers as ES modules even when production uses IIFE format.
      worker = import.meta.env.DEV
        ? new Worker(new URL('./font-patch.worker.ts', import.meta.url), { type: 'module' })
        : new Worker(new URL('./font-patch.worker.ts', import.meta.url))
    }
    return worker
  }

  return {
    capabilities: {
      ready: true,
      supportsFreeze: true,
      supportsCjk: true,
      supportsNerdFont: true,
      supportsWoff2: true,
      trackingIssue: 'https://github.com/subframe7536/maple-font/issues/906',
    },

    async build(
      options: FontBuildOptions,
      onProgress?: (progress: FontBuildProgress) => void,
      signal?: AbortSignal,
    ): Promise<FontBuildArtifact> {
      const releaseTag = options.releaseTag?.trim() || DEFAULT_RELEASE_TAG
      const resolved = resolveReleaseArchive(
        {
          width: options.width,
          format: options.format,
          hinted: options.hinted,
          cjk: options.cjk,
          nerdFont: options.nerdFont,
        },
        releaseTag,
      )
      const outputBaseName = buildOutputBaseName(
        options.familyName,
        options.normalPreset,
        options.ligature,
        options.width,
      )
      const outputArchiveName = buildOutputArchiveFilename(options)

      let inputBytes: Uint8Array
      let inputKind: 'zip' | 'font' = 'zip'
      let inputFilename = resolved.archiveName
      let sourceLabel = resolved.archiveName

      if (options.localFile) {
        onProgress?.({
          stage: 'checking',
          percent: null,
          currentFile: options.localFile.name,
          message: options.localFile.name,
        })
        inputBytes = new Uint8Array(await options.localFile.arrayBuffer())
        inputFilename = options.localFile.name
        inputKind = isFontFile(inputFilename) ? 'font' : 'zip'
        if (inputKind === 'zip' && !isZipBytes(inputBytes)) {
          throw new FontBuildError(
            'invalid-file',
            `Selected file "${inputFilename}" is not a valid ZIP archive or supported font file (.ttf, .otf, .woff2).`,
          )
        }
        sourceLabel = `local:${inputFilename}`
      } else {
        onProgress?.({
          stage: 'checking',
          percent: null,
          message: resolved.archiveName,
        })
        let downloaded: { bytes: Uint8Array; fromCache: boolean; mirrorLabel: string }
        try {
          downloaded = await downloadReleaseArchive(resolved.githubUrl, {
            customMirror: options.customMirror,
            signal,
            onMirrorChange: (mirrorLabel, mirrorIndex, mirrorCount) => {
              onProgress?.({
                stage: 'downloading',
                percent: null,
                mirrorLabel,
                mirrorIndex,
                mirrorCount,
                fromCache: false,
                message: mirrorLabel,
              })
            },
            onProgress: (p) => {
              const pct = p.total ? Math.min(100, Math.max(0, Math.round((p.loaded / p.total) * 100))) : null
              onProgress?.({
                stage: 'downloading',
                percent: pct,
                loadedBytes: p.loaded,
                totalBytes: p.total,
                mirrorLabel: p.mirrorLabel,
                fromCache: p.mirrorLabel === 'cache',
                message: p.mirrorLabel,
              })
            },
          })
        } catch (error) {
          if (error instanceof DOMException && error.name === 'AbortError') {
            throw error
          }
          if (error instanceof FontDownloadError) {
            const kind: FontBuildErrorKind =
              error.kind === 'cancelled' ? 'network' : error.kind
            throw new FontBuildError(kind, error.technicalDetails)
          }
          throw new FontBuildError('network', error instanceof Error ? error.message : String(error))
        }
        inputBytes = downloaded.bytes.slice()
        sourceLabel = downloaded.fromCache
          ? `${resolved.archiveName} (cached)`
          : `${resolved.archiveName} (${downloaded.mirrorLabel})`
      }

      if (signal?.aborted) {
        throw new DOMException('Build cancelled', 'AbortError')
      }

      const activeWorker = getWorker()
      const requestId = nextRequestId++

      return new Promise<FontBuildArtifact>((resolve, reject) => {
        const cleanup = () => {
          activeWorker.removeEventListener('message', onMessage)
          activeWorker.removeEventListener('error', onError)
          signal?.removeEventListener('abort', onAbort)
        }

        const onAbort = () => {
          cleanup()
          activeWorker.terminate()
          worker = null
          reject(new DOMException('Build cancelled', 'AbortError'))
        }

        const onMessage = (event: MessageEvent<WorkerResponse>) => {
          const msg = event.data
          if (msg.id !== requestId) {
            return
          }
          if (msg.type === 'progress') {
            onProgress?.({
              stage: msg.stage,
              percent: msg.percent,
              currentFile: msg.currentFile,
              fileIndex: msg.fileIndex,
              fileCount: msg.fileCount,
              message: msg.message,
            })
            return
          }
          cleanup()
          if (msg.type === 'error') {
            reject(new FontBuildError(msg.kind ?? 'patch', msg.message))
            return
          }
          onProgress?.({
            stage: 'done',
            percent: 100,
            currentFile: msg.filename,
            fileCount: msg.patchedFiles,
            message: msg.filename,
          })
          resolve({
            filename: msg.filename,
            mimeType: msg.mimeType,
            bytes: msg.bytes,
            warnings: msg.warnings,
            sourceLabel,
            patchedFiles: msg.patchedFiles,
          })
        }

        const onError = (event: ErrorEvent) => {
          cleanup()
          reject(new FontBuildError('patch', event.message || 'Font patch worker failed unexpectedly.'))
        }

        activeWorker.addEventListener('message', onMessage)
        activeWorker.addEventListener('error', onError)
        signal?.addEventListener('abort', onAbort, { once: true })

        activeWorker.postMessage(
          {
            id: requestId,
            kind: inputKind,
            filename: inputFilename,
            bytes: inputBytes,
            patchConfigJson: toPatchConfigJson(options),
            buildConfigJson: toBuildConfigJson(options),
            baseFamily: resolved.baseFamily,
            outputBaseName,
            outputArchiveName,
            includeItalic: options.includeItalic,
          },
          [inputBytes.buffer],
        )
      })
    },

    dispose() {
      if (worker) {
        worker.terminate()
        worker = null
      }
    },
  }
}

export function triggerArtifactDownload(artifact: FontBuildArtifact): void {
  const blob = new Blob([artifact.bytes.slice().buffer], { type: artifact.mimeType })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = artifact.filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
