/**
 * Download GitHub Release archives through configurable CORS-capable mirrors/proxies,
 * with in-memory + CacheStorage reuse and ZIP magic verification.
 *
 * Mirrors use the same `{url}` prefix template convention as `github_mirror` in `config.json`
 * (e.g. `https://proxy.example/{url}`).
 */

const CACHE_NAME = 'maple-font-release-cache-v1'
const ZIP_MAGIC_0 = 0x50 // 'P'
const ZIP_MAGIC_1 = 0x4b // 'K'
const STALL_TIMEOUT_MS = 20_000

export type FontDownloadErrorKind = 'network' | 'http' | 'invalid-zip' | 'cancelled'

export interface MirrorAttemptError {
  label: string
  error: string
}

export class FontDownloadError extends Error {
  readonly kind: FontDownloadErrorKind
  readonly technicalDetails: string
  readonly attempts: readonly MirrorAttemptError[]

  constructor(
    kind: FontDownloadErrorKind,
    technicalDetails: string,
    attempts: readonly MirrorAttemptError[] = [],
  ) {
    super(technicalDetails)
    this.name = 'FontDownloadError'
    this.kind = kind
    this.technicalDetails = technicalDetails
    this.attempts = attempts
  }
}

const ENV_MIRRORS = ((import.meta.env.VITE_MAPLE_DOWNLOAD_MIRRORS as string | undefined) ?? '')
  .split(',')
  .map((item) => item.trim())
  .filter(Boolean)

/**
 * Built-in CORS fallback chain. Override or prepend at runtime via `customMirror`
 * or at build time via `VITE_MAPLE_DOWNLOAD_MIRRORS` (comma-separated templates).
 */
export const DEFAULT_CORS_MIRRORS: readonly string[] =
  ENV_MIRRORS.length > 0
    ? ENV_MIRRORS
    : [
        'https://gh-proxy.com/{url}',
        'https://gh-proxy.org/{url}',
        'https://cors.133909.best/{url}',
      ]

export const MIRROR_PRESETS: readonly { label: string; template: string }[] =
  DEFAULT_CORS_MIRRORS.map((template) => {
    let label = template
    try {
      label = new URL(template.replace('{url}', 'https://github.com/')).host
    } catch {
      // Keep raw template label.
    }
    return { label, template }
  })

const memoryCache = new Map<string, Uint8Array>()

export interface DownloadProgress {
  loaded: number
  total: number | null
  url: string
  mirrorLabel: string
}

export function applyMirrorTemplate(githubUrl: string, mirror: string): string {
  const trimmed = mirror.trim()
  if (!trimmed) {
    return githubUrl
  }
  if (trimmed.includes('{url}')) {
    return trimmed.replace('{url}', githubUrl)
  }
  const normalized = trimmed.replace(/\/+$/, '')
  if (normalized.startsWith('http://') || normalized.startsWith('https://')) {
    return `${normalized}/${githubUrl}`
  }
  return githubUrl.replace('https://github.com/', `https://${normalized}/`)
}

export function buildMirrorCandidates(
  githubUrl: string,
  customMirror?: string,
): Array<{ url: string; label: string }> {
  const templates: string[] = []
  const custom = customMirror?.trim()
  if (custom) {
    templates.push(custom)
  }
  for (const fallback of DEFAULT_CORS_MIRRORS) {
    if (!templates.includes(fallback)) {
      templates.push(fallback)
    }
  }
  // Always append the direct GitHub URL as a final attempt (works in environments with CORS overrides).
  templates.push('')

  return templates.map((tpl) => {
    if (!tpl) {
      return { url: githubUrl, label: 'github.com' }
    }
    const resolved = applyMirrorTemplate(githubUrl, tpl)
    let label = tpl
    try {
      label = new URL(resolved).host
    } catch {
      // Keep raw label on non-standard template.
    }
    return { url: resolved, label }
  })
}

export function isZipBytes(bytes: Uint8Array): boolean {
  return bytes.length >= 4 && bytes[0] === ZIP_MAGIC_0 && bytes[1] === ZIP_MAGIC_1
}

export async function hasCachedArchive(cacheKey: string): Promise<boolean> {
  if (memoryCache.has(cacheKey)) {
    return true
  }
  if (typeof caches === 'undefined') {
    return false
  }
  try {
    const cache = await caches.open(CACHE_NAME)
    const response = await cache.match(cacheKey)
    return Boolean(response)
  } catch {
    return false
  }
}

async function readCachedArchive(cacheKey: string): Promise<Uint8Array | null> {
  const inMemory = memoryCache.get(cacheKey)
  if (inMemory) {
    return inMemory
  }
  if (typeof caches === 'undefined') {
    return null
  }
  try {
    const cache = await caches.open(CACHE_NAME)
    const response = await cache.match(cacheKey)
    if (!response) {
      return null
    }
    const bytes = new Uint8Array(await response.arrayBuffer())
    if (!isZipBytes(bytes)) {
      await cache.delete(cacheKey)
      return null
    }
    memoryCache.set(cacheKey, bytes)
    return bytes
  } catch {
    return null
  }
}

async function writeCachedArchive(cacheKey: string, bytes: Uint8Array): Promise<void> {
  memoryCache.set(cacheKey, bytes)
  if (typeof caches === 'undefined') {
    return
  }
  try {
    const cache = await caches.open(CACHE_NAME)
    const payload = bytes.slice().buffer
    await cache.put(
      cacheKey,
      new Response(payload, {
        headers: {
          'content-type': 'application/zip',
          'content-length': String(bytes.byteLength),
        },
      }),
    )
  } catch {
    // Ignore storage quota or private-browsing cache errors.
  }
}

async function fetchWithProgress(
  url: string,
  mirrorLabel: string,
  onProgress?: (progress: DownloadProgress) => void,
  signal?: AbortSignal,
  stallTimeoutMs: number = STALL_TIMEOUT_MS,
): Promise<Uint8Array> {
  const attemptAbort = new AbortController()
  let timedOut = false
  let timer: ReturnType<typeof setTimeout> | undefined

  const resetTimer = () => {
    if (timer !== undefined) clearTimeout(timer)
    timer = setTimeout(() => {
      timedOut = true
      attemptAbort.abort()
    }, stallTimeoutMs)
  }

  const onParentAbort = () => attemptAbort.abort()
  if (signal?.aborted) {
    throw new DOMException('Download cancelled', 'AbortError')
  }
  signal?.addEventListener('abort', onParentAbort, { once: true })
  resetTimer()

  try {
    const response = await fetch(url, {
      signal: attemptAbort.signal,
      credentials: 'omit',
      mode: 'cors',
    })
    if (!response.ok) {
      throw new FontDownloadError('http', `HTTP ${response.status} from ${mirrorLabel}`)
    }

    const contentLength = response.headers.get('content-length')
    const total = contentLength ? Number.parseInt(contentLength, 10) : null
    const validTotal = total !== null && Number.isFinite(total) && total > 0 ? total : null

    if (!response.body) {
      const bytes = new Uint8Array(await response.arrayBuffer())
      resetTimer()
      onProgress?.({ loaded: bytes.byteLength, total: validTotal ?? bytes.byteLength, url, mirrorLabel })
      return bytes
    }

    const reader = response.body.getReader()
    const chunks: Uint8Array[] = []
    let loaded = 0
    while (true) {
      const { done, value } = await reader.read()
      if (done) {
        break
      }
      resetTimer()
      if (value && value.byteLength > 0) {
        chunks.push(value)
        loaded += value.byteLength
        onProgress?.({ loaded, total: validTotal, url, mirrorLabel })
      }
    }

    const result = new Uint8Array(loaded)
    let offset = 0
    for (const chunk of chunks) {
      result.set(chunk, offset)
      offset += chunk.byteLength
    }
    return result
  } catch (error) {
    if (timedOut) {
      throw new FontDownloadError('network', `Stall timeout (${Math.round(stallTimeoutMs / 1000)}s) from ${mirrorLabel}`)
    }
    if (signal?.aborted) {
      throw new DOMException('Download cancelled', 'AbortError')
    }
    throw error
  } finally {
    if (timer !== undefined) clearTimeout(timer)
    signal?.removeEventListener('abort', onParentAbort)
  }
}

export async function downloadReleaseArchive(
  githubUrl: string,
  options?: {
    customMirror?: string
    onProgress?: (progress: DownloadProgress) => void
    onMirrorChange?: (mirrorLabel: string, index: number, total: number) => void
    signal?: AbortSignal
    stallTimeoutMs?: number
  },
): Promise<{ bytes: Uint8Array; fromCache: boolean; mirrorLabel: string }> {
  const cached = await readCachedArchive(githubUrl)
  if (cached) {
    options?.onProgress?.({
      loaded: cached.byteLength,
      total: cached.byteLength,
      url: githubUrl,
      mirrorLabel: 'cache',
    })
    return { bytes: cached, fromCache: true, mirrorLabel: 'cache' }
  }

  const candidates = buildMirrorCandidates(githubUrl, options?.customMirror)
  const attempts: MirrorAttemptError[] = []
  let lastKind: FontDownloadErrorKind = 'network'

  for (let i = 0; i < candidates.length; i += 1) {
    const candidate = candidates[i]
    if (!candidate) continue
    if (options?.signal?.aborted) {
      throw new DOMException('Download cancelled', 'AbortError')
    }
    options?.onMirrorChange?.(candidate.label, i + 1, candidates.length)
    try {
      const bytes = await fetchWithProgress(
        candidate.url,
        candidate.label,
        options?.onProgress,
        options?.signal,
        options?.stallTimeoutMs,
      )
      if (!isZipBytes(bytes)) {
        throw new FontDownloadError('invalid-zip', `Invalid ZIP payload from ${candidate.label}`)
      }
      await writeCachedArchive(githubUrl, bytes)
      return { bytes, fromCache: false, mirrorLabel: candidate.label }
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        throw error
      }
      if (error instanceof FontDownloadError) {
        lastKind = error.kind
      } else {
        lastKind = 'network'
      }
      const message = error instanceof Error ? error.message : String(error)
      attempts.push({ label: candidate.label, error: message })
    }
  }

  const details = attempts.map((a) => `${a.label}: ${a.error}`).join('\n')
  throw new FontDownloadError(lastKind, details, attempts)
}
