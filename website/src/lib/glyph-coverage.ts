/**
 * Detect whether a local/system font family is actually installed by comparing
 * rendered canvas advance widths against distinct baseline generic families.
 */
const PROBE_TEXT = 'mmmmmmmmmmlli1Il0O@$&%W#'
const PROBE_SIZE = '48px'
const BASELINES = ['monospace', 'serif', 'sans-serif'] as const

const probeCache = new Map<string, boolean>()

export function isLocalFontAvailable(familyName: string): boolean {
  if (typeof document === 'undefined') {
    return true
  }
  const normalized = familyName.trim()
  if (!normalized) {
    return false
  }
  const cached = probeCache.get(normalized)
  if (cached !== undefined) {
    return cached
  }
  try {
    const canvas = document.createElement('canvas')
    const ctx = canvas.getContext('2d')
    if (!ctx) {
      return true
    }
    const baseWidths = BASELINES.map((base) => {
      ctx.font = `${PROBE_SIZE} ${base}`
      return ctx.measureText(PROBE_TEXT).width
    })
    let found = false
    for (let i = 0; i < BASELINES.length; i++) {
      ctx.font = `${PROBE_SIZE} "${normalized}", ${BASELINES[i]}`
      if (ctx.measureText(PROBE_TEXT).width !== baseWidths[i]) {
        found = true
        break
      }
    }
    probeCache.set(normalized, found)
    return found
  } catch {
    return true
  }
}

export function clearFontProbeCache(familyName?: string): void {
  if (familyName) {
    probeCache.delete(familyName)
  } else {
    probeCache.clear()
  }
}
