export type FontWidth = 'default' | 'narrow' | 'slim'
export type FontFormat = 'ttf' | 'otf' | 'woff2'
export type CjkLocale = 'none' | 'cn' | 'tc' | 'jp' | 'kr'

export interface OpenTypeFeatureDef {
  id: string
  category: 'core' | 'cv' | 'cv-italic' | 'cv-cn' | 'ss'
  since: string
  label: string
  sample: string
  featured?: boolean
  italicOnly?: boolean
  cnOnly?: boolean
}

export const QUICK_FEATURE_IDS = ['calt', 'zero', 'cv01', 'cv02', 'ss01', 'ss08'] as const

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

export const OPENTYPE_FEATURES: readonly OpenTypeFeatureDef[] = [
  // Core
  {
    id: 'calt',
    category: 'core',
    since: 'v7.0',
    label: 'Smart coding & arrow ligatures',
    sample: '=> !== === -> <==>',
    featured: true,
  },
  {
    id: 'zero',
    category: 'core',
    since: 'v7.0',
    label: 'Dotted zero style variant (default is slashed)',
    sample: '0 0xA12 1024',
    featured: true,
  },

  // Character Variants (cvXX)
  { id: 'cv01', category: 'cv', since: 'v7.0', label: 'Normalize @ $ & % Q => ->', sample: '@ $ & % Q ->', featured: true },
  { id: 'cv02', category: 'cv', since: 'v7.0', label: 'Alternative a with top arm', sample: 'alpha data', featured: true },
  { id: 'cv03', category: 'cv', since: 'v7.0', label: 'Alternative i without left bottom bar', sample: 'init item' },
  { id: 'cv04', category: 'cv', since: 'v7.0', label: 'Alternative l with left bottom bar', sample: 'list loop' },
  { id: 'cv05', category: 'cv', since: 'v7.1', label: 'Double-story g', sample: 'glyph grid' },
  { id: 'cv06', category: 'cv', since: 'v7.1', label: 'Alternative i without bottom bar', sample: 'index info' },
  { id: 'cv07', category: 'cv', since: 'v7.1', label: 'Alternative J without top bar', sample: 'JSON Java' },
  { id: 'cv08', category: 'cv', since: 'v7.1', label: 'Alternative r with bottom bar', sample: 'return run' },
  { id: 'cv09', category: 'cv', since: 'v7.5', label: 'Alternative 7 with middle bar', sample: '7 70 7536' },
  { id: 'cv10', category: 'cv', since: 'v7.5', label: 'Alternative Z and z with middle bar', sample: 'Z z zero' },
  { id: 'cv11', category: 'cv', since: 'v7.7', label: 'Alternative f with bottom bar', sample: 'fn float' },
  { id: 'cv12', category: 'cv', since: 'v8.0', label: 'Alternative u without tail', sample: 'use unit' },
  { id: 'cv13', category: 'cv', since: 'v8.0', label: 'Rounded y', sample: 'yield type' },
  { id: 'cv61', category: 'cv', since: 'v7.1', label: 'Straight tail , and ;', sample: 'a, b; c,' },
  { id: 'cv62', category: 'cv', since: 'v7.1', label: 'Larger opening ?', sample: 'a ?? b : c' },
  { id: 'cv63', category: 'cv', since: 'v7.1', label: 'Arrow style <=', sample: 'a <= b' },
  { id: 'cv64', category: 'cv', since: 'v7.3', label: 'Horizontal bar <= and >=', sample: 'x <= y >= z' },
  { id: 'cv65', category: 'cv', since: 'v7.3', label: 'Handwriting style &', sample: 'A & B && C' },
  { id: 'cv66', category: 'cv', since: 'v7.8', label: 'Alternative pipe arrows', sample: '|> <| <|>' },
  { id: 'cv67', category: 'cv', since: 'v8.0', label: 'Longer vertical bar |', sample: 'a | b || c' },
  { id: 'cv68', category: 'cv', since: 'v8.0', label: 'Two-bar ===', sample: 'a === b' },
  { id: 'cv69', category: 'cv', since: 'v8.0', label: 'Normalize @', sample: '@Log @user' },

  // Italic Only
  { id: 'cv31', category: 'cv-italic', since: 'v7.0', label: 'Italic a with top arm', sample: 'alpha class', italicOnly: true },
  { id: 'cv32', category: 'cv-italic', since: 'v7.0', label: 'Italic f without bottom tail', sample: 'function flow', italicOnly: true },
  { id: 'cv33', category: 'cv-italic', since: 'v7.0', label: 'Italic i & j with bars', sample: 'import json', italicOnly: true },
  { id: 'cv34', category: 'cv-italic', since: 'v7.0', label: 'Italic k without center circle', sample: 'key kind', italicOnly: true },
  { id: 'cv35', category: 'cv-italic', since: 'v7.0', label: 'Italic l without center tail', sample: 'let label', italicOnly: true },
  { id: 'cv36', category: 'cv-italic', since: 'v7.0', label: 'Italic x without tails', sample: 'export next', italicOnly: true },
  { id: 'cv37', category: 'cv-italic', since: 'v7.0', label: 'Italic y straight intersection', sample: 'yield async', italicOnly: true },
  { id: 'cv38', category: 'cv-italic', since: 'v7.1', label: 'Italic double-story g', sample: 'glyph arg', italicOnly: true },
  { id: 'cv39', category: 'cv-italic', since: 'v7.1', label: 'Italic i without bottom bar', sample: 'item init', italicOnly: true },
  { id: 'cv40', category: 'cv-italic', since: 'v7.1', label: 'Italic J without top bar', sample: 'JSON Java', italicOnly: true },
  { id: 'cv41', category: 'cv-italic', since: 'v7.1', label: 'Italic r with bottom bar', sample: 'return ref', italicOnly: true },
  { id: 'cv42', category: 'cv-italic', since: 'v7.5', label: 'Italic 7 with middle bar', sample: '7 70 7536', italicOnly: true },
  { id: 'cv43', category: 'cv-italic', since: 'v7.5', label: 'Italic Z and z with middle bar', sample: 'Z z zone', italicOnly: true },
  { id: 'cv44', category: 'cv-italic', since: 'v7.7', label: 'Italic f with bottom bar', sample: 'for fn', italicOnly: true },
  { id: 'cv45', category: 'cv-italic', since: 'v8.0', label: 'Italic u without tail', sample: 'use null', italicOnly: true },
  { id: 'cv46', category: 'cv-italic', since: 'v8.0', label: 'Italic l with left bottom bar', sample: 'local list', italicOnly: true },
  { id: 'cv47', category: 'cv-italic', since: 'v8.0', label: 'Curly italic f', sample: 'flow final', italicOnly: true },

  // CN Only
  { id: 'cv95', category: 'cv-cn', since: 'v8.0', label: 'Full-width Roman & enclosed', sample: 'Ⅻ ① ⓐ', cnOnly: true },
  { id: 'cv96', category: 'cv-cn', since: 'v7.0', label: 'Full-width quotes', sample: '“a” ‘b’', cnOnly: true },
  { id: 'cv97', category: 'cv-cn', since: 'v7.0', label: 'Full-width ellipsis', sample: 'a…b …', cnOnly: true },
  { id: 'cv98', category: 'cv-cn', since: 'v7.0', label: 'Full-width emdash', sample: 'a—b —', cnOnly: true },
  { id: 'cv99', category: 'cv-cn', since: 'v7.0', label: 'Traditional centered punctuation', sample: '，。、；：！？', cnOnly: true },

  // Stylistic Sets (ssXX)
  { id: 'ss01', category: 'ss', since: 'v7.0', label: 'Broken multiple equals', sample: '== === != !==', featured: true },
  { id: 'ss02', category: 'ss', since: 'v7.0', label: 'Broken compare and equal', sample: '<= >= <= >=', },
  { id: 'ss03', category: 'ss', since: 'v7.0', label: 'Case-insensitive status tags', sample: '[todo] [Info]' },
  { id: 'ss04', category: 'ss', since: 'v7.0', label: 'Broken multiple underscores', sample: '__ #__ init' },
  { id: 'ss05', category: 'ss', since: 'v7.0', label: 'Revert thin backslash escapes', sample: "\\\\ \\' \\." },
  { id: 'ss06', category: 'ss', since: 'v7.0', label: 'Break italic connected strokes', sample: 'all ill ull', italicOnly: true },
  { id: 'ss07', category: 'ss', since: 'v7.0', label: 'Relax >> and >>> conditions', sample: 'a >> b >>> c' },
  { id: 'ss08', category: 'ss', since: 'v7.0', label: 'Double-headed & reverse arrows', sample: '>>= -<< ->> >>-', featured: true },
  { id: 'ss09', category: 'ss', since: 'v7.1', label: 'Tilde equal as not equal', sample: 'a ~= b' },
  { id: 'ss10', category: 'ss', since: 'v7.1', label: 'Approx equal / not equal', sample: 'a =~ b !~ c' },
  { id: 'ss11', category: 'ss', since: 'v7.1', label: 'Extra punctuation equals', sample: '|= /= ?= &=' },
  { id: 'ss12', category: 'ss', since: 'v8.0', label: 'Bulgarian Cyrillic forms', sample: 'д г л п т' },
  { id: 'ss13', category: 'ss', since: 'v8.0', label: 'Serbian Cyrillic forms', sample: 'б г д п т' },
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
