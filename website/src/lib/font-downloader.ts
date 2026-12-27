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
    : ['https://gh-proxy.com/{url}', 'https://gh-proxy.org/{url}']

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
): Promise<Uint8Array> {
  const response = await fetch(url, {
    signal,
    credentials: 'omit',
    mode: 'cors',
  })
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} from ${mirrorLabel}`)
  }

  const contentLength = response.headers.get('content-length')
  const total = contentLength ? Number.parseInt(contentLength, 10) : null
  const validTotal = total !== null && Number.isFinite(total) && total > 0 ? total : null

  if (!response.body) {
    const bytes = new Uint8Array(await response.arrayBuffer())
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
}

export async function downloadReleaseArchive(
  githubUrl: string,
  options?: {
    customMirror?: string
    onProgress?: (progress: DownloadProgress) => void
    signal?: AbortSignal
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
  const errors: string[] = []

  for (const candidate of candidates) {
    if (options?.signal?.aborted) {
      throw new DOMException('Download cancelled', 'AbortError')
    }
    try {
      const bytes = await fetchWithProgress(
        candidate.url,
        candidate.label,
        options?.onProgress,
        options?.signal,
      )
      if (!isZipBytes(bytes)) {
        throw new Error(`Invalid ZIP payload from ${candidate.label}`)
      }
      await writeCachedArchive(githubUrl, bytes)
      return { bytes, fromCache: false, mirrorLabel: candidate.label }
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        throw error
      }
      const message = error instanceof Error ? error.message : String(error)
      errors.push(`${candidate.label}: ${message}`)
    }
  }

  throw new Error(
    `Failed to download release archive through all configured mirrors (${errors.join('; ')}). You can download the archive manually and drop it in.`,
  )
}
