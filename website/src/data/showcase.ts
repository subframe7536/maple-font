export interface ArrowToken {
  text: string
  tone?: 'ink' | 'muted' | 'accent' | 'accent-alt'
}

// Varied asymmetric mix of short, medium, and extra-long genuine infinite arrow ligatures
// so bar dividers sit at irregular intervals with no repetitive column rhythm.
export const INFINITE_ARROW_TOKENS: readonly ArrowToken[] = [
  { text: '|--|----->', tone: 'ink' },
  { text: '=>', tone: 'accent' },
  { text: '=====|', tone: 'ink' },
  { text: '<-', tone: 'muted' },
  { text: '<------->', tone: 'ink' },
  { text: '|->', tone: 'accent-alt' },
  { text: '~~~~~~~~~', tone: 'ink' },
  { text: '|-----|-->', tone: 'ink' },
  { text: '==|', tone: 'accent' },
  { text: '|----|---|-->', tone: 'ink' },
  { text: '~>', tone: 'muted' },
  { text: '<==|=====', tone: 'ink' },
  { text: '|===>', tone: 'accent-alt' },
  { text: '--|----|---|', tone: 'ink' },
  { text: '<->', tone: 'muted' },
  { text: '|===|==|', tone: 'ink' },
  { text: '~~~>', tone: 'accent' },
  { text: '~~~~~~~~~~~', tone: 'ink' },
  { text: '<===|', tone: 'muted' },
  { text: '<~~~~~~~>', tone: 'ink' },
  { text: '->', tone: 'accent' },
  { text: '<-----|---|', tone: 'ink' },
  { text: '|==|', tone: 'accent-alt' },
  { text: '|--|----|------>', tone: 'ink' },
  { text: '---|', tone: 'muted' },
  { text: '====|==|====|', tone: 'ink' },
  { text: '~~>', tone: 'accent-alt' },
  { text: '|---|--|------|', tone: 'ink' },
  { text: '<--|', tone: 'accent' },
  { text: '-----|---|----|--->', tone: 'ink' },
  { text: '===>', tone: 'muted' },
  { text: '<~~~~~~~~>', tone: 'ink' },
  { text: '<---', tone: 'accent-alt' },
  { text: '|==|=====|===>', tone: 'ink' },
  { text: '<~~~>', tone: 'accent' },
  { text: '<==|====|==|====>', tone: 'ink' },
  { text: '---->', tone: 'muted' },
  { text: '~~~~~~~~~~~~~~~>', tone: 'ink' },
  { text: '<-----------|', tone: 'ink' },
  { text: '<====', tone: 'accent-alt' },
]

export interface DiffSegment {
  text: string
  italic?: boolean
  changed?: boolean
}

// Structured lines highlighting Default vs Normal differences (cv01/cv02/cv33-cv36/cv61/cv62/cv69/ss05-ss08).
export const NORMAL_PRESET_LINES: readonly (readonly DiffSegment[])[] = [
  [
    { text: 'cl', italic: true, changed: true },
    { text: 'ass', italic: true },
    { text: ' Test {' },
  ],
  [
    { text: '  pr', italic: true },
    { text: 'i', italic: true, changed: true },
    { text: 'v', italic: true },
    { text: 'a', italic: true, changed: true },
    { text: 'te', italic: true },
    { text: ' n' },
    { text: 'a', changed: true },
    { text: 'me: str' },
    { text: 'i', italic: false },
    { text: 'ng' },
    { text: ';', changed: true },
  ],
  [],
  [
    { text: '  ' },
    { text: '@', changed: true },
    { text: 'Log' },
  ],
  [
    { text: '  pub', italic: true },
    { text: 'li', italic: true, changed: true },
    { text: 'c', italic: true },
    { text: ' query(): void {' },
  ],
  [
    { text: '    console.log(`Hello' },
    { text: ',', changed: true },
    { text: ' ' },
    { text: '$', changed: true },
    { text: '{' },
    { text: 'th', italic: true },
    { text: 'i', italic: true, changed: true },
    { text: 's', italic: true },
    { text: '.n' },
    { text: 'a', changed: true },
    { text: 'me} ' },
    { text: '-->', changed: true },
    { text: '`);' },
  ],
  [{ text: '  }' }],
  [{ text: '}' }],
]

export interface NerdFontIconSample {
  name: string
  glyph: string
  inkWidth: number
}

// Exact codepoints & ink widths for NF preview specimens (+ terminal lock U+F023).
export const NERD_FONT_ICON_SAMPLES: readonly NerdFontIconSample[] = [
  { name: 'folder', glyph: '\uea83', inkWidth: 874 },
  { name: 'file-code', glyph: '\ueae9', inkWidth: 814 },
  { name: 'terminal', glyph: '\uea85', inkWidth: 874 },
  { name: 'source-control', glyph: '\uea68', inkWidth: 750 },
  { name: 'GitHub', glyph: '\uea84', inkWidth: 961 },
  { name: 'lock', glyph: '\uf023', inkWidth: 808 },
]

export const WIDTH_COMPARE_GRID = [
  'A7λx Q2#m N8$ν R5%k T6&p',
  'B3!q W6*y C9+d H2=s J0?f',
  'K8:r M4;u P1,e X7.c V5/n',
  'Z6[t L3]g D5{a F0}w S9_h',
].join('\n')

export const WIDTH_COMPARE_VARIANTS = [
  { id: 'default', label: 'Default', subtitle: 'Standard', units: 600 },
  { id: 'narrow', label: 'Narrow', subtitle: 'Compact', units: 550 },
  { id: 'slim', label: 'Slim', subtitle: 'Ultra-narrow', units: 500 },
] as const

export const HEADER_LIGATURES: readonly ArrowToken[] = [
  { text: '<==', tone: 'accent' },
  { text: '++' },
  { text: '##' },
  { text: '<<' },
  { text: '&&' },
  { text: '--' },
  { text: '!==' },
  { text: '??' },
  { text: '//' },
  { text: '||' },
  { text: '>>' },
  { text: '=>', tone: 'accent-alt' },
  { text: '~~' },
  { text: '-->', tone: 'accent' },
]

export const HEADER_TAGS: readonly string[] = [
  'Variable',
  'Ligature',
  'NF',
  'CN',
  'TC',
  'JP',
  'KR',
]
