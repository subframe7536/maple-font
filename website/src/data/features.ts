export type FontWidth = 'default' | 'narrow' | 'slim'
export type FontFormat = 'ttf' | 'otf' | 'woff2'
export type CjkLocale = 'none' | 'cn' | 'tc' | 'jp' | 'kr'
export type CjkRegionCode = 'CN' | 'TC' | 'JP' | 'KR'

export const CJK_REGION_BY_KEY: Record<Exclude<CjkLocale, 'none'>, CjkRegionCode> = {
  cn: 'CN',
  tc: 'TC',
  jp: 'JP',
  kr: 'KR',
}

export const CJK_REGION_BY_LOCALE: Record<string, CjkRegionCode> = {
  'zh-CN': 'CN',
  'zh-TW': 'TC',
  ja: 'JP',
  ko: 'KR',
}

export interface OpenTypeFeatureDef {
  id: string
  category: 'core' | 'cv' | 'cv-italic' | 'cv-cn' | 'ss'
  since: string
  label: string
  sample: string
  /** Compact sample shown in Playground horizontal OFF vs ON comparison cells. Defaults to `sample`. */
  compareSample?: string
  featured?: boolean
  italicOnly?: boolean
  cnOnly?: boolean
}

export const QUICK_FEATURE_IDS = ['calt', 'zero', 'cv01', 'cv02', 'ss01', 'ss08'] as const

export const COMMON_FEATURE_IDS = [
  'calt',
  'zero',
  'cv01',
  'cv02',
  'cv03',
  'cv04',
  'cv33',
  'cv35',
  'cv41',
  'cv45',
  'ss01',
  'ss05',
] as const

// Exact NORMAL_ENABLED_FEATURES from scripts/feature/catalog.py
export const NORMAL_PRESET_FEATURES = [
  'cv01',
  'cv02',
  'cv33',
  'cv34',
  'cv35',
  'cv36',
  'cv61',
  'cv62',
  'cv69',
  'ss05',
  'ss06',
  'ss07',
  'ss08',
] as const

// Character variants whose rules match `.liga` glyphs produced by `calt`.
export const CALT_DEPENDENT_CV_IDS: ReadonlySet<string> = new Set([
  'cv01',
  'cv61',
  'cv62',
  'cv63',
  'cv64',
  'cv65',
  'cv66',
  'cv67',
  'cv68',
  'cv69',
])

export const OPENTYPE_FEATURES: readonly OpenTypeFeatureDef[] = [
  // Core
  {
    id: 'calt',
    category: 'core',
    since: 'v7.0',
    label: 'Smart coding & arrow ligatures',
    sample: '=> !== === -> <==>',
    compareSample: '!==',
    featured: true,
  },
  {
    id: 'zero',
    category: 'core',
    since: 'v7.0',
    label: 'Dotted zero style variant (default is slashed)',
    sample: '0 0xA12 1024',
    compareSample: '0',
    featured: true,
  },

  // Character Variants (cvXX)
  { id: 'cv01', category: 'cv', since: 'v7.0', label: 'Normalize @ $ & % Q => ->', sample: '@ $ & % Q ->', compareSample: '@$&Q', featured: true },
  { id: 'cv02', category: 'cv', since: 'v7.0', label: 'Alternative a with top arm', sample: 'alpha data', compareSample: 'a', featured: true },
  { id: 'cv03', category: 'cv', since: 'v7.0', label: 'Alternative i without left bottom bar', sample: 'init item', compareSample: 'i' },
  { id: 'cv04', category: 'cv', since: 'v7.0', label: 'Alternative l with left bottom bar', sample: 'list loop', compareSample: 'l' },
  { id: 'cv05', category: 'cv', since: 'v7.1', label: 'Double-story g', sample: 'glyph grid', compareSample: 'g' },
  { id: 'cv06', category: 'cv', since: 'v7.1', label: 'Alternative i without bottom bar', sample: 'index info', compareSample: 'i' },
  { id: 'cv07', category: 'cv', since: 'v7.1', label: 'Alternative J without top bar', sample: 'JSON Java', compareSample: 'J' },
  { id: 'cv08', category: 'cv', since: 'v7.1', label: 'Alternative r with bottom bar', sample: 'return run', compareSample: 'r' },
  { id: 'cv09', category: 'cv', since: 'v7.5', label: 'Alternative 7 with middle bar', sample: '7 70 7536', compareSample: '7' },
  { id: 'cv10', category: 'cv', since: 'v7.5', label: 'Alternative Z and z with middle bar', sample: 'Z z zero', compareSample: 'Zz' },
  { id: 'cv11', category: 'cv', since: 'v7.7', label: 'Alternative f with bottom bar', sample: 'fn float', compareSample: 'f' },
  { id: 'cv12', category: 'cv', since: 'v8.0', label: 'Alternative u without tail', sample: 'use unit', compareSample: 'u' },
  { id: 'cv13', category: 'cv', since: 'v8.0', label: 'Rounded y', sample: 'yield type', compareSample: 'y' },
  { id: 'cv14', category: 'cv', since: 'v8.1', label: 'Alternative f with bottom tail', sample: 'fn float', compareSample: 'f' },
  { id: 'cv15', category: 'cv', since: 'v8.1', label: 'Alternative k with center circle', sample: 'key kind', compareSample: 'k' },
  { id: 'cv61', category: 'cv', since: 'v7.1', label: 'Straight tail , and ;', sample: 'a, b; c,', compareSample: ',;' },
  { id: 'cv62', category: 'cv', since: 'v7.1', label: 'Larger opening ?', sample: 'a ?? b : c', compareSample: '?' },
  { id: 'cv63', category: 'cv', since: 'v7.1', label: 'Arrow style <=', sample: 'a <= b', compareSample: '<=' },
  { id: 'cv64', category: 'cv', since: 'v7.3', label: 'Horizontal bar <= and >=', sample: 'x <= y >= z', compareSample: '<= >=' },
  { id: 'cv65', category: 'cv', since: 'v7.3', label: 'Handwriting style &', sample: 'A & B && C', compareSample: '&' },
  { id: 'cv66', category: 'cv', since: 'v7.8', label: 'Alternative pipe arrows', sample: '|> <| <|>', compareSample: '|>' },
  { id: 'cv67', category: 'cv', since: 'v8.0', label: 'Longer vertical bar |', sample: 'a | b || c', compareSample: '|' },
  { id: 'cv68', category: 'cv', since: 'v8.0', label: 'Two-bar ===', sample: 'a === b', compareSample: '===' },
  { id: 'cv69', category: 'cv', since: 'v8.0', label: 'Normalize @', sample: '@Log @user', compareSample: '@' },

  // Italic Only
  { id: 'cv31', category: 'cv-italic', since: 'v7.0', label: 'Italic a with top arm', sample: 'alpha class', compareSample: 'a', italicOnly: true },
  { id: 'cv32', category: 'cv-italic', since: 'v7.0', label: 'Italic f without bottom tail', sample: 'function flow', compareSample: 'f', italicOnly: true },
  { id: 'cv33', category: 'cv-italic', since: 'v7.0', label: 'Italic i & j with bars', sample: 'import json', compareSample: 'ij', italicOnly: true },
  { id: 'cv34', category: 'cv-italic', since: 'v7.0', label: 'Italic k without center circle', sample: 'key kind', compareSample: 'k', italicOnly: true },
  { id: 'cv35', category: 'cv-italic', since: 'v7.0', label: 'Italic l without center tail', sample: 'let label', compareSample: 'l', italicOnly: true },
  { id: 'cv36', category: 'cv-italic', since: 'v7.0', label: 'Italic x without tails', sample: 'export next', compareSample: 'x', italicOnly: true },
  { id: 'cv37', category: 'cv-italic', since: 'v7.0', label: 'Italic y straight intersection', sample: 'yield async', compareSample: 'y', italicOnly: true },
  { id: 'cv38', category: 'cv-italic', since: 'v7.1', label: 'Italic double-story g', sample: 'glyph arg', compareSample: 'g', italicOnly: true },
  { id: 'cv39', category: 'cv-italic', since: 'v7.1', label: 'Italic i without bottom bar', sample: 'item init', compareSample: 'i', italicOnly: true },
  { id: 'cv40', category: 'cv-italic', since: 'v7.1', label: 'Italic J without top bar', sample: 'JSON Java', compareSample: 'J', italicOnly: true },
  { id: 'cv41', category: 'cv-italic', since: 'v7.1', label: 'Italic r with bottom bar', sample: 'return ref', compareSample: 'r', italicOnly: true },
  { id: 'cv42', category: 'cv-italic', since: 'v7.5', label: 'Italic 7 with middle bar', sample: '7 70 7536', compareSample: '7', italicOnly: true },
  { id: 'cv43', category: 'cv-italic', since: 'v7.5', label: 'Italic Z and z with middle bar', sample: 'Z z zone', compareSample: 'Zz', italicOnly: true },
  { id: 'cv44', category: 'cv-italic', since: 'v7.7', label: 'Italic f with bottom bar', sample: 'for fn', compareSample: 'f', italicOnly: true },
  { id: 'cv45', category: 'cv-italic', since: 'v8.0', label: 'Italic u without tail', sample: 'use null', compareSample: 'u', italicOnly: true },
  { id: 'cv46', category: 'cv-italic', since: 'v8.0', label: 'Italic l with left bottom bar', sample: 'local list', compareSample: 'l', italicOnly: true },
  { id: 'cv47', category: 'cv-italic', since: 'v8.0', label: 'Curly italic f', sample: 'flow final', compareSample: 'f', italicOnly: true },

  // CN Only
  { id: 'cv95', category: 'cv-cn', since: 'v8.0', label: 'Full-width Roman & enclosed', sample: 'Ⅻ ① ⓐ', compareSample: 'Ⅻ①', cnOnly: true },
  { id: 'cv96', category: 'cv-cn', since: 'v7.0', label: 'Full-width quotes', sample: '“a” ‘b’', compareSample: '“”', cnOnly: true },
  { id: 'cv97', category: 'cv-cn', since: 'v7.0', label: 'Full-width ellipsis', sample: 'a…b …', compareSample: '…', cnOnly: true },
  { id: 'cv98', category: 'cv-cn', since: 'v7.0', label: 'Full-width emdash', sample: 'a—b —', compareSample: '—', cnOnly: true },
  { id: 'cv99', category: 'cv-cn', since: 'v7.0', label: 'Traditional centered punctuation', sample: '，。、；：！？', compareSample: '，。', cnOnly: true },

  // Stylistic Sets (ssXX)
  { id: 'ss01', category: 'ss', since: 'v7.0', label: 'Broken multiple equals', sample: '== === != !==', compareSample: '== !=', featured: true },
  { id: 'ss02', category: 'ss', since: 'v7.0', label: 'Broken compare and equal', sample: '<= >= <= >=', compareSample: '<= >=' },
  { id: 'ss03', category: 'ss', since: 'v7.0', label: 'Case-insensitive status tags', sample: '[todo] [Info]', compareSample: '[todo]' },
  { id: 'ss04', category: 'ss', since: 'v7.0', label: 'Broken multiple underscores', sample: '__ #__ init', compareSample: '__' },
  { id: 'ss05', category: 'ss', since: 'v7.0', label: 'Revert thin backslash escapes', sample: "\\\\ \\' \\.", compareSample: "\\\\ \\'" },
  { id: 'ss06', category: 'ss', since: 'v7.0', label: 'Break italic connected strokes', sample: 'all ill ull', compareSample: 'all', italicOnly: true },
  { id: 'ss07', category: 'ss', since: 'v7.0', label: 'Relax >> and >>> conditions', sample: 'a >> b >>> c', compareSample: '>>' },
  { id: 'ss08', category: 'ss', since: 'v7.0', label: 'Double-headed & reverse arrows', sample: '>>= -<< ->> >>-', compareSample: '>>=', featured: true },
  { id: 'ss09', category: 'ss', since: 'v7.1', label: 'Tilde equal as not equal', sample: 'a ~= b', compareSample: '~=' },
  { id: 'ss10', category: 'ss', since: 'v7.1', label: 'Approx equal / not equal', sample: 'a =~ b !~ c', compareSample: '=~ !~' },
  { id: 'ss11', category: 'ss', since: 'v7.1', label: 'Extra punctuation equals', sample: '|= /= ?= &=', compareSample: '|= /=' },
  { id: 'ss12', category: 'ss', since: 'v8.0', label: 'Bulgarian Cyrillic forms', sample: 'д г л п т', compareSample: 'дт' },
  { id: 'ss13', category: 'ss', since: 'v8.0', label: 'Serbian Cyrillic forms', sample: 'б г д п т', compareSample: 'бд' },
]

export function toFontFeatureSettings(enabled: ReadonlySet<string>): string {
  const parts: string[] = []
  parts.push(`"calt" ${enabled.has('calt') ? 1 : 0}`)
  for (const feat of OPENTYPE_FEATURES) {
    if (feat.id === 'calt') {
      continue
    }
    if (enabled.has(feat.id)) {
      parts.push(`"${feat.id}" 1`)
    }
  }
  return parts.join(', ')
}

export type PlaygroundPresetId =
  | 'default'
  | 'normal'
  | 'minimal'
  | 'expressive'
  | 'terminal'
  | 'reading'

export interface PlaygroundPresetDef {
  id: PlaygroundPresetId
  features: readonly string[]
  width?: FontWidth
  lineHeight?: number
  italic?: boolean
}

export const PLAYGROUND_PRESETS: readonly PlaygroundPresetDef[] = [
  { id: 'default', features: ['calt'] },
  { id: 'normal', features: ['calt', ...NORMAL_PRESET_FEATURES] },
  { id: 'minimal', features: ['zero', 'cv01', 'cv61'] },
  { id: 'expressive', features: ['calt', 'zero', 'ss03', 'ss08', 'cv05', 'cv47'] },
  { id: 'terminal', features: ['calt', 'zero', 'cv04', 'cv09', 'ss08'], width: 'narrow' },
  { id: 'reading', features: ['calt', 'zero', 'cv61', 'cv62', 'cv96', 'cv97', 'cv98'], lineHeight: 1.8 },
]

export function computeFeatureDiff(
  current: ReadonlySet<string>,
  baseline: ReadonlySet<string>,
): { added: string[]; removed: string[] } {
  const added: string[] = []
  const removed: string[] = []
  for (const id of current) {
    if (!baseline.has(id)) added.push(id)
  }
  for (const id of baseline) {
    if (!current.has(id)) removed.push(id)
  }
  return { added: added.sort(), removed: removed.sort() }
}

/**
 * Match an OpenType feature against user search input including tags (`cv01`),
 * labels, raw sample text, and single characters/operators (`@`, `0`, `=>`, `italic`).
 */
export function matchFeatureQuery(
  feat: OpenTypeFeatureDef,
  rawQuery: string,
  extraSearchText?: string,
): boolean {
  const q = rawQuery.trim().toLowerCase()
  if (!q) {
    return true
  }
  if (
    feat.id.toLowerCase().includes(q) ||
    feat.label.toLowerCase().includes(q) ||
    feat.sample.toLowerCase().includes(q)
  ) {
    return true
  }
  if (extraSearchText && extraSearchText.toLowerCase().includes(q)) {
    return true
  }
  if (q === 'italic' || q === 'cursive') {
    return Boolean(feat.italicOnly)
  }
  if (q === 'cjk' || q === 'cn' || q === 'punctuation') {
    return Boolean(feat.cnOnly)
  }
  if (q === 'arrow' || q === 'arrows') {
    return feat.id === 'calt' || feat.id === 'cv63' || feat.id === 'cv66' || feat.id === 'ss08'
  }
  if (q === 'tag' || q === 'tags') {
    return feat.id === 'calt' || feat.id === 'ss03'
  }
  if (q === 'ligature' || q === 'liga') {
    return feat.id === 'calt' || feat.category === 'ss'
  }
  return false
}

export function cjkFontFamily(region: 'CN' | 'TC' | 'JP' | 'KR', width: FontWidth = 'default'): string {
  const tag = width === 'narrow' ? ' NR' : width === 'slim' ? ' SL' : ''
  return `"Maple Mono CJK ${region}${tag}", "Maple Mono CJK Subset${tag}", "Maple Mono CJK ${region}", "Maple Mono CJK Subset"`
}

export function widthFontFamily(width: FontWidth): string {
  if (width === 'narrow') {
    return '"Maple Preview CN CV", "Maple Mono NR VF", "Maple Mono VF", var(--font-cjk-nr-chain), var(--font-cjk-chain), var(--font-cjk-fallback), monospace'
  }
  if (width === 'slim') {
    return '"Maple Preview CN CV", "Maple Mono SL VF", "Maple Mono VF", var(--font-cjk-sl-chain), var(--font-cjk-chain), var(--font-cjk-fallback), monospace'
  }
  return '"Maple Preview CN CV", "Maple Mono VF", var(--font-cjk-chain), var(--font-cjk-fallback), monospace'
}
