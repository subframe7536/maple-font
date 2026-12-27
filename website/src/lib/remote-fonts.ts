export type RemoteFontStatus = 'idle' | 'loading' | 'loaded' | 'error'

export interface RemoteFontSpec {
  id: string
  familyName: string
  stylesheets: readonly string[]
  descriptors: readonly string[]
}

const SAMPLE_TEXT = 'const maple = 0123456789 -> => !== === // [TODO]'
const LOAD_TIMEOUT_MS = 12_000

const stylesheetPromises = new Map<string, Promise<void>>()
const fontPromises = new Map<string, Promise<RemoteFontStatus>>()
const fontStatuses = new Map<string, RemoteFontStatus>()

function loadStylesheet(href: string): Promise<void> {
  const existing = stylesheetPromises.get(href)
  if (existing) {
    return existing
  }

  const promise = new Promise<void>((resolve, reject) => {
    const existingLink = document.head.querySelector<HTMLLinkElement>(
      `link[rel="stylesheet"][href="${CSS.escape(href)}"]`,
    )
    if (existingLink) {
      if (existingLink.dataset.loaded === 'true') {
        resolve()
        return
      }
      if (existingLink.dataset.loaded === 'error') {
        reject(new Error(`Failed to load stylesheet: ${href}`))
        return
      }
      existingLink.addEventListener('load', () => resolve(), { once: true })
      existingLink.addEventListener(
        'error',
        () => reject(new Error(`Failed to load stylesheet: ${href}`)),
        { once: true },
      )
      return
    }

    const link = document.createElement('link')
    link.rel = 'stylesheet'
    link.href = href
    link.crossOrigin = 'anonymous'
    link.dataset.mapleCompareFont = 'true'
    link.addEventListener(
      'load',
      () => {
        link.dataset.loaded = 'true'
        resolve()
      },
      { once: true },
    )
    link.addEventListener(
      'error',
      () => {
        link.dataset.loaded = 'error'
        reject(new Error(`Failed to load stylesheet: ${href}`))
      },
      { once: true },
    )
    document.head.appendChild(link)
  })

  stylesheetPromises.set(href, promise)
  promise.catch(() => {
    stylesheetPromises.delete(href)
  })
  return promise
}

function normalizeFamily(name: string): string {
  return name.trim().replace(/^["']|["']$/g, '').toLowerCase()
}

function hasLoadedFace(familyName: string): boolean {
  const target = normalizeFamily(familyName)
  for (const face of document.fonts) {
    if (normalizeFamily(face.family) === target && face.status === 'loaded') {
      return true
    }
  }
  return false
}

export function getRemoteFontStatus(id: string): RemoteFontStatus {
  return fontStatuses.get(id) ?? 'idle'
}

export function loadRemoteFont(spec: RemoteFontSpec): Promise<RemoteFontStatus> {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return Promise.resolve('idle')
  }

  const cachedStatus = fontStatuses.get(spec.id)
  if (cachedStatus === 'loaded') {
    return Promise.resolve('loaded')
  }

  const inflight = fontPromises.get(spec.id)
  if (inflight) {
    return inflight
  }

  fontStatuses.set(spec.id, 'loading')

  const task = (async (): Promise<RemoteFontStatus> => {
    let timeoutId: number | undefined
    try {
      const timeoutPromise = new Promise<never>((_, reject) => {
        timeoutId = window.setTimeout(() => {
          reject(new Error(`Timed out loading font ${spec.familyName}`))
        }, LOAD_TIMEOUT_MS)
      })

      const work = (async () => {
        await Promise.all(spec.stylesheets.map(loadStylesheet))
        await Promise.allSettled(
          spec.descriptors.map((desc) => document.fonts.load(desc, SAMPLE_TEXT)),
        )
        return hasLoadedFace(spec.familyName) ? 'loaded' : 'error'
      })()

      const result = await Promise.race([work, timeoutPromise])
      fontStatuses.set(spec.id, result)
      return result
    } catch {
      fontStatuses.set(spec.id, 'error')
      return 'error'
    } finally {
      if (timeoutId !== undefined) {
        window.clearTimeout(timeoutId)
      }
      fontPromises.delete(spec.id)
    }
  })()

  fontPromises.set(spec.id, task)
  return task
}
