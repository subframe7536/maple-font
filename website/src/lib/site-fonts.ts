import { withBase } from './base-path'

interface SiteFont {
  family: string
  file: string
  descriptors: FontFaceDescriptors
  lazy?: boolean
}

export interface CjkLoadProgress {
  loadedBytes: number
  totalBytes: number
  percent: number
}

const latin: SiteFont[] = ['', 'NR', 'SL'].flatMap((variant) =>
  ['normal', 'italic'].map((style) => ({
    family: variant ? `Maple Mono ${variant} VF` : 'Maple Mono VF',
    file: `MapleMono${variant}${style === 'italic' ? '-Italic' : ''}[wght]-VF.woff2`,
    descriptors: { weight: '100 800', style },
    // Progressive load Narrow/Slim width variants on demand instead of blocking initial paint.
    lazy: Boolean(variant),
  })),
)

const previews: SiteFont[] = ['', 'Mono', 'Propo'].map((variant) => ({
  family: variant ? `Maple Preview NF ${variant}` : 'Maple Preview NF',
  file: `MapleMono-NF${variant ? `-${variant}` : ''}-preview.woff2`,
  descriptors: { weight: '400' },
  lazy: Boolean(variant),
}))

// Read the generator's Unicode ranges without attaching a stylesheet to the page.
async function readSubsets(url: string, signal: AbortSignal): Promise<SiteFont[]> {
  const response = await fetch(url, { signal })
  if (!response.ok) throw new Error(`HTTP ${response.status} loading ${url}`)
  const sheet = new CSSStyleSheet()
  sheet.replaceSync(await response.text())
  const fonts: SiteFont[] = []
  for (const rule of sheet.cssRules) {
    if (!(rule instanceof CSSFontFaceRule)) continue
    const style = rule.style
    const file = style.getPropertyValue('src').match(/(MapleMono-[\w-]+\.woff2)/)?.[1]
    if (!file) throw new Error(`Invalid font source in ${url}`)
    const family = style.fontFamily.replace(/["']/g, '')
    fonts.push({
      file,
      family,
      descriptors: {
        weight: style.fontWeight,
        style: style.fontStyle,
        unicodeRange: style.getPropertyValue('unicode-range') || 'U+0-10FFFF',
      },
      lazy: family === 'Maple Preview CN CV' || family.endsWith(' NR') || family.endsWith(' SL'),
    })
  }
  return fonts
}

async function fetchFontBytes(
  file: string,
  signal: AbortSignal,
  onChunk: (loaded: number, total: number) => void,
): Promise<ArrayBuffer> {
  const url = withBase(`/fonts/${file}`)
  const response = await fetch(url, { signal })
  if (!response.ok) throw new Error(`HTTP ${response.status} loading ${url}`)
  const total = Number(response.headers.get('content-length')) || 0
  const reader = response.body?.getReader()
  if (!reader) throw new Error(`Missing font data: ${file}`)
  const chunks: Uint8Array<ArrayBuffer>[] = []
  let loaded = 0
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    chunks.push(value)
    loaded += value.byteLength
    onChunk(loaded, total)
  }
  const bytes = await new Blob(chunks).arrayBuffer()
  onChunk(bytes.byteLength, total || bytes.byteLength)
  return bytes
}

/** Load core Latin variable fonts, NF preview, and lazily register shared CJK subsets (not full locale subsets). */
export async function loadSiteFonts(
  signal: AbortSignal,
  onProgress: (percent: number) => void,
): Promise<FontFace[]> {
  const shared = await readSubsets(withBase('/fonts/cjk-shared.css'), signal)
  const missing = ['CN', 'TC', 'JP', 'KR'].filter(
    (region) =>
      !shared.some(
        (font) =>
          font.family === `Maple Mono CJK ${region}` &&
          font.file === `MapleMono-${region}-shared-subset.woff2`,
      ),
  )
  if (missing.length) throw new Error(`Missing shared CJK subsets: ${missing.join(', ')}`)

  const progressiveShared = shared.map((font) => ({ ...font, lazy: true }))
  const fonts = [...latin, ...previews, ...progressiveShared]
  const eagerCount = Math.max(1, fonts.filter((font) => !font.lazy).length)
  const progress = fonts.map(() => 0)
  return Promise.all(
    fonts.map(async ({ family, file, descriptors, lazy }, index) => {
      const url = withBase(`/fonts/${file}`)
      if (lazy) {
        return new FontFace(family, `url("${url}")`, descriptors)
      }
      const bytes = await fetchFontBytes(file, signal, (loaded, total) => {
        if (total > 0) {
          progress[index] = 0.9 * Math.min(1, loaded / total)
          onProgress((100 * progress.reduce((sum, value) => sum + value, 0)) / eagerCount)
        }
      })
      const face = await new FontFace(family, bytes, descriptors).load()
      progress[index] = 1
      onProgress((100 * progress.reduce((sum, value) => sum + value, 0)) / eagerCount)
      return face
    }),
  )
}

/** Load the active CJK locale subsets with real byte-level progress and lazy NR/SL faces. */
export async function loadCjkFonts(
  localeUrl: string,
  signal: AbortSignal,
  onProgress: (progress: CjkLoadProgress) => void,
): Promise<FontFace[]> {
  const local = await readSubsets(localeUrl, signal)

  for (const style of ['normal', 'italic']) {
    if (
      !local.some(
        (font) => font.family === 'Maple Mono CJK Subset' && font.descriptors.style === style,
      )
    ) {
      throw new Error(`Missing ${style} subset in ${localeUrl}`)
    }
  }

  const fonts = local
  const loadedByFile = fonts.map(() => 0)
  const totalByFile = fonts.map(() => 0)

  const emitProgress = () => {
    const loadedBytes = loadedByFile.reduce((sum, value) => sum + value, 0)
    const totalBytes = totalByFile.reduce((sum, value) => sum + value, 0)
    const percent = totalBytes > 0 ? Math.min(100, Math.round((100 * loadedBytes) / totalBytes)) : 0
    onProgress({ loadedBytes, totalBytes, percent })
  }

  return Promise.all(
    fonts.map(async ({ family, file, descriptors, lazy }, index) => {
      const url = withBase(`/fonts/${file}`)
      if (lazy) {
        return new FontFace(family, `url("${url}")`, descriptors)
      }
      const bytes = await fetchFontBytes(file, signal, (loaded, total) => {
        loadedByFile[index] = loaded
        if (total > 0) totalByFile[index] = total
        emitProgress()
      })
      const face = await new FontFace(family, bytes, descriptors).load()
      loadedByFile[index] = bytes.byteLength
      if (!totalByFile[index]) totalByFile[index] = bytes.byteLength
      emitProgress()
      return face
    }),
  )
}
