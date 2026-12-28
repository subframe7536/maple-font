import { withBase } from './base-path'

interface SiteFont {
  family: string
  file: string
  descriptors: FontFaceDescriptors
  lazy?: boolean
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
      lazy: family === 'Maple Preview CN CV',
    })
  }
  return fonts
}

export async function loadSiteFonts(
  localeUrl: string | null,
  signal: AbortSignal,
  onProgress: (percent: number) => void,
): Promise<FontFace[]> {
  const [shared, local] = await Promise.all([
    readSubsets(withBase('/fonts/cjk-shared.css'), signal),
    localeUrl ? readSubsets(localeUrl, signal) : [],
  ])
  // The generator omits rules for unavailable bases. All four comparison rows
  // must use their own regional font, even on the English page.
  const missing = ['CN', 'TC', 'JP', 'KR'].filter((region) =>
    !shared.some((font) => font.family === `Maple Mono CJK ${region}` &&
      font.file === `MapleMono-${region}-shared-subset.woff2`),
  )
  if (missing.length) throw new Error(`Missing shared CJK subsets: ${missing.join(', ')}`)
  if (localeUrl) {
    for (const style of ['normal', 'italic']) {
      if (!local.some((font) => font.family === 'Maple Mono CJK Subset' && font.descriptors.style === style)) {
        throw new Error(`Missing ${style} subset in ${localeUrl}`)
      }
    }
  }
  const progressiveShared = shared.map((font) => ({ ...font, lazy: true }))
  const fonts = [...latin, ...previews, ...progressiveShared, ...local]
  const eagerCount = Math.max(1, fonts.filter((font) => !font.lazy).length)
  const progress = fonts.map(() => 0)
  return Promise.all(fonts.map(async ({ family, file, descriptors, lazy }, index) => {
    const url = withBase(`/fonts/${file}`)
    const update = (fraction: number) => {
      if (lazy) return
      progress[index] = fraction
      onProgress(100 * progress.reduce((sum, value) => sum + value, 0) / eagerCount)
    }
    if (lazy) {
      update(1)
      return new FontFace(family, `url("${url}")`, descriptors)
    }
    const response = await fetch(url, { signal })
    if (!response.ok) throw new Error(`HTTP ${response.status} loading ${url}`)
    const size = Number(response.headers.get('content-length'))
    const reader = response.body?.getReader()
    if (!reader) throw new Error(`Missing font data: ${file}`)
    const chunks: Uint8Array<ArrayBuffer>[] = []
    let loaded = 0
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      chunks.push(value)
      loaded += value.byteLength
      if (size > 0) update(0.9 * Math.min(1, loaded / size))
    }
    const bytes = await new Blob(chunks).arrayBuffer()
    const face = await new FontFace(family, bytes, descriptors).load()
    update(1)
    return face
  }))
}
