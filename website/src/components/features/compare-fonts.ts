import type { RemoteFontSpec } from '../../lib/remote-fonts'

export type CompareMode = 'split' | 'side' | 'toggle'

export interface FontCompareOption {
  value: string
  label: string
  family: string
  features?: string
  /** Approximate x-height / em ratio for optional Match x-height comparison. */
  xHeightRatio: number
  /** Local system font family name probed via canvas metric fingerprinting. */
  probeName?: string
  remote?: RemoteFontSpec
  isLocalUpload?: boolean
}

export const MAPLE_FONT_FAMILY =
  '"Maple Mono VF", "Maple Mono CJK CN", "Maple Mono CJK TC", "Maple Mono CJK JP", "Maple Mono CJK KR", "Maple Mono CJK Subset", monospace'
export const MAPLE_X_HEIGHT = 0.55

export const DEFAULT_CUSTOM_CODE = `// Paste or type your own code to compare fairly
export const compare = (a: string, b: string) => {
  return a !== b ? \`\${a} => \${b}\` : "identical (0xA12)";
};`

function fontsourceSpec(
  id: string,
  familyName: string,
  pkg: string,
  variant: 'italic' | 'medium',
): RemoteFontSpec {
  const base = `https://cdn.jsdelivr.net/npm/@fontsource/${pkg}@latest`
  if (variant === 'italic') {
    return {
      id,
      familyName,
      stylesheets: [`${base}/400.css`, `${base}/400-italic.css`],
      descriptors: [`400 14px "${familyName}"`, `italic 400 14px "${familyName}"`],
    }
  }
  return {
    id,
    familyName,
    stylesheets: [`${base}/400.css`, `${base}/500.css`],
    descriptors: [`400 14px "${familyName}"`, `500 14px "${familyName}"`],
  }
}

export const DEFAULT_COMPARE_OPTION: FontCompareOption = {
  value: 'jetbrains',
  label: 'JetBrains Mono',
  family: '"JetBrains Mono", ui-monospace, monospace',
  features: '"calt" 1',
  xHeightRatio: 0.55,
  remote: fontsourceSpec('jetbrains', 'JetBrains Mono', 'jetbrains-mono', 'italic'),
}

export const BUILTIN_COMPARE_OPTIONS: readonly FontCompareOption[] = [
  DEFAULT_COMPARE_OPTION,
  {
    value: 'fira',
    label: 'Fira Code',
    family: '"Fira Code", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.53,
    remote: fontsourceSpec('fira', 'Fira Code', 'fira-code', 'medium'),
  },
  {
    value: 'cascadia',
    label: 'Cascadia Code',
    family: '"Cascadia Code", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.53,
    remote: fontsourceSpec('cascadia', 'Cascadia Code', 'cascadia-code', 'italic'),
  },
  {
    value: 'geist',
    label: 'Geist Mono',
    family: '"Geist Mono", ui-monospace, monospace',
    xHeightRatio: 0.54,
    remote: fontsourceSpec('geist', 'Geist Mono', 'geist-mono', 'medium'),
  },
  {
    value: 'commit',
    label: 'Commit Mono',
    family: '"Commit Mono", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.52,
    remote: fontsourceSpec('commit', 'Commit Mono', 'commit-mono', 'italic'),
  },
  {
    value: 'monaspace',
    label: 'Monaspace Neon',
    family: '"Monaspace Neon", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.53,
    remote: fontsourceSpec('monaspace', 'Monaspace Neon', 'monaspace-neon', 'italic'),
  },
  {
    value: 'iosevka',
    label: 'Iosevka',
    family: '"Iosevka", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.52,
    remote: fontsourceSpec('iosevka', 'Iosevka', 'iosevka', 'italic'),
  },
  {
    value: 'victor',
    label: 'Victor Mono',
    family: '"Victor Mono", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.52,
    remote: fontsourceSpec('victor', 'Victor Mono', 'victor-mono', 'italic'),
  },
  {
    value: 'hack',
    label: 'Hack',
    family: '"Hack", ui-monospace, monospace',
    xHeightRatio: 0.547,
    remote: {
      id: 'hack',
      familyName: 'Hack',
      stylesheets: ['https://cdn.jsdelivr.net/npm/hack-font@3/build/web/hack.css'],
      descriptors: ['400 14px "Hack"', 'italic 400 14px "Hack"'],
    },
  },
  {
    value: 'source-code',
    label: 'Source Code Pro',
    family: '"Source Code Pro", ui-monospace, monospace',
    xHeightRatio: 0.486,
    remote: fontsourceSpec('source-code', 'Source Code Pro', 'source-code-pro', 'italic'),
  },
  {
    value: 'ibm-plex',
    label: 'IBM Plex Mono',
    family: '"IBM Plex Mono", ui-monospace, monospace',
    xHeightRatio: 0.516,
    remote: fontsourceSpec('ibm-plex', 'IBM Plex Mono', 'ibm-plex-mono', 'italic'),
  },
  {
    value: 'ubuntu',
    label: 'Ubuntu Mono',
    family: '"Ubuntu Mono", ui-monospace, monospace',
    xHeightRatio: 0.51,
    remote: fontsourceSpec('ubuntu', 'Ubuntu Mono', 'ubuntu-mono', 'italic'),
  },
  {
    value: 'sf-mono',
    label: 'SF Mono / Menlo',
    family: '"SF Mono", Menlo, ui-monospace, monospace',
    xHeightRatio: 0.547,
    probeName: 'SF Mono',
  },
  {
    value: 'consolas',
    label: 'Consolas',
    family: 'Consolas, ui-monospace, monospace',
    xHeightRatio: 0.494,
    probeName: 'Consolas',
  },
  {
    value: 'courier',
    label: 'Courier New',
    family: '"Courier New", ui-monospace, monospace',
    xHeightRatio: 0.423,
    probeName: 'Courier New',
  },
]
