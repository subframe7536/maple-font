import type { UnifiedFontConfig } from '../lib/font-config'
import { resolveExactFamilyName } from '../lib/release-matrix'

export interface PackageRecipe {
  id: 'homebrew' | 'scoop' | 'arch' | 'nix' | 'cdn'
  label: string
  command: string
  platform: string
  /** True when the package manager tracks this exact variant directly. */
  exactSupport: boolean
  noteKey?: 'exact' | 'nfFallback' | 'directDownloadRecommended' | 'cjkHint'
}

export type AppConfigTarget = 'vscode' | 'jetbrains' | 'windows-terminal' | 'wezterm' | 'ghostty' | 'css'

export interface AppConfigSnippet {
  id: AppConfigTarget
  label: string
  filename: string
  code: string
  /** True if the app supports per-tag OpenType feature toggles (`cvXX`, `ssXX`, `zero`). */
  supportsOpenTypeFeatures: boolean
  /** True if user selected extra features that this app cannot enable natively. */
  needsBakedFont: boolean
}

function brewCaskName(config: UnifiedFontConfig): { cask: string; exact: boolean } {
  const { style, width, cjk, nerdFont, ligature } = config.selection
  if (width !== 'default' || !ligature || nerdFont === 'mono' || nerdFont === 'propo') {
    return { cask: 'font-maple-mono-nf', exact: false }
  }
  const parts = ['font-maple-mono']
  if (style === 'normal') parts.push('normal')
  if (cjk !== 'none') {
    parts.push('nf', cjk)
  } else if (nerdFont === 'default') {
    parts.push('nf')
  }
  return { cask: parts.join('-'), exact: true }
}

function scoopPackageName(config: UnifiedFontConfig): { pkg: string; exact: boolean } {
  const { style, width, cjk, nerdFont, ligature } = config.selection
  if (width !== 'default' || !ligature || nerdFont === 'mono' || nerdFont === 'propo') {
    return { pkg: 'Maple-Mono-NF', exact: false }
  }
  const parts = ['Maple-Mono']
  if (style === 'normal') parts.push('Normal')
  if (cjk !== 'none') {
    parts.push('NF', cjk.toUpperCase())
  } else if (nerdFont === 'default') {
    parts.push('NF')
  }
  return { pkg: parts.join('-'), exact: true }
}

function archPackageName(config: UnifiedFontConfig): { pkg: string; exact: boolean } {
  const { style, width, cjk, nerdFont, ligature } = config.selection
  if (width !== 'default' || !ligature || nerdFont === 'mono' || nerdFont === 'propo') {
    return { pkg: 'ttf-maplemono-nf-unhinted', exact: false }
  }
  const suffix = config.build.hinted ? '' : '-unhinted'
  if (cjk !== 'none') {
    const mid = style === 'normal' ? 'normal-nf' : 'nf'
    return { pkg: `ttf-maplemono-${mid}-${cjk}${suffix}`, exact: style === 'default' && cjk === 'cn' }
  }
  if (nerdFont === 'default') {
    const mid = style === 'normal' ? 'normal-nf' : 'nf'
    return { pkg: `ttf-maplemono-${mid}${suffix}`, exact: style === 'default' }
  }
  return { pkg: `ttf-maplemono${suffix}`, exact: style === 'default' }
}

function nixPackageAttr(config: UnifiedFontConfig): { attr: string; exact: boolean } {
  const { style, width, cjk, nerdFont, ligature } = config.selection
  if (width !== 'default' || nerdFont === 'mono' || nerdFont === 'propo') {
    return { attr: 'NF-unhinted', exact: false }
  }
  const parts: string[] = []
  if (style === 'normal') parts.push('Normal')
  if (!ligature) parts.push('NL')
  if (cjk !== 'none') {
    parts.push('NF', cjk.toUpperCase())
  } else if (nerdFont === 'default') {
    parts.push('NF')
  } else {
    parts.push('truetype')
  }
  if (!config.build.hinted && (nerdFont !== 'none' || cjk !== 'none')) {
    parts.push('unhinted')
  }
  return {
    attr: parts.join('-'),
    exact: style === 'default' && ligature && (cjk === 'none' || cjk === 'cn'),
  }
}

export function buildPackageRecipes(config: UnifiedFontConfig): readonly PackageRecipe[] {
  const brew = brewCaskName(config)
  const scoop = scoopPackageName(config)
  const arch = archPackageName(config)
  const nix = nixPackageAttr(config)
  const isPureLatin = config.selection.cjk === 'none' && config.selection.nerdFont === 'none'

  return [
    {
      id: 'homebrew',
      label: 'Homebrew',
      command: `brew install --cask ${brew.cask}`,
      platform: 'macOS & Linux',
      exactSupport: brew.exact,
      noteKey: brew.exact ? 'exact' : 'directDownloadRecommended',
    },
    {
      id: 'scoop',
      label: 'Scoop',
      command: `scoop bucket add nerd-fonts\nscoop install ${scoop.pkg}`,
      platform: 'Windows',
      exactSupport: scoop.exact,
      noteKey: scoop.exact ? 'exact' : 'directDownloadRecommended',
    },
    {
      id: 'arch',
      label: 'Arch',
      command: `paru -S ${arch.pkg}`,
      platform: 'archlinuxcn',
      exactSupport: arch.exact,
      noteKey: arch.exact ? 'exact' : 'directDownloadRecommended',
    },
    {
      id: 'nix',
      label: 'Nix',
      command: `fonts.packages = [ pkgs.maple-mono.${nix.attr} ];`,
      platform: 'Nixpkgs',
      exactSupport: nix.exact,
      noteKey: nix.exact ? 'exact' : 'directDownloadRecommended',
    },
    {
      id: 'cdn',
      label: 'CDN',
      command: isPureLatin
        ? 'npm install @fontsource/maple-mono'
        : 'npm install @fontsource/maple-mono\n# Latin only — use direct download for NF / CJK subsets',
      platform: 'Web / Fontsource',
      exactSupport: isPureLatin && config.selection.style === 'default' && config.selection.width === 'default',
      noteKey: isPureLatin ? 'exact' : 'directDownloadRecommended',
    },
  ]
}

export function buildFeatureSettingsCss(
  ligature: boolean,
  extraFeatures: readonly string[],
): string {
  const tags = [`"calt" ${ligature ? 1 : 0}`]
  for (const id of [...new Set(extraFeatures)].sort()) {
    if (id !== 'calt') {
      tags.push(`"${id}" 1`)
    }
  }
  return tags.join(', ')
}

export function buildAppConfigSnippets(config: UnifiedFontConfig): readonly AppConfigSnippet[] {
  const familyName = resolveExactFamilyName({
    baseFamily: config.build.familyName,
    style: config.selection.style,
    ligature: config.selection.ligature,
    width: config.selection.width,
    nerdFont: config.selection.nerdFont,
    cjk: config.selection.cjk,
  })
  const extra = [...new Set(config.extraFeatures)].filter((id) => id !== 'calt').sort()
  const liga = config.selection.ligature
  const fontSize = config.preview.fontSize
  const lineHeight = Number(config.preview.lineHeight.toFixed(2))
  const weight = config.preview.weight
  const cssFeatures = buildFeatureSettingsCss(liga, extra)
  const vscodeLigatures = extra.length > 0 ? `'calt' ${liga ? 1 : 0}, ${extra.map((id) => `'${id}' 1`).join(', ')}` : liga
  const hasExtra = extra.length > 0
  const luaFeatures = [liga ? 'calt=1' : 'calt=0', ...extra.map((id) => `${id}=1`)].map((t) => `'${t}'`).join(', ')
  const ghosttyFeatures = [liga ? 'calt' : '-calt', ...extra].map((f) => `font-feature = ${f}`).join('\n')

  return [
    {
      id: 'vscode',
      label: 'VS Code / Cursor',
      filename: 'settings.json',
      supportsOpenTypeFeatures: true,
      needsBakedFont: false,
      code: JSON.stringify(
        {
          'editor.fontFamily': `'${familyName}', monospace`,
          'editor.fontSize': fontSize,
          'editor.lineHeight': lineHeight,
          'editor.fontWeight': String(weight),
          'editor.fontLigatures': vscodeLigatures,
        },
        null,
        2,
      ),
    },
    {
      id: 'wezterm',
      label: 'WezTerm',
      filename: 'wezterm.lua',
      supportsOpenTypeFeatures: true,
      needsBakedFont: false,
      code: [
        `config.font = wezterm.font('${familyName}', { weight = ${weight} })`,
        `config.font_size = ${fontSize}`,
        `config.line_height = ${lineHeight}`,
        `config.harfbuzz_features = { ${luaFeatures} }`,
      ].join('\n'),
    },
    {
      id: 'ghostty',
      label: 'Ghostty',
      filename: 'config',
      supportsOpenTypeFeatures: true,
      needsBakedFont: false,
      code: [
        `font-family = ${familyName}`,
        `font-size = ${fontSize}`,
        ghosttyFeatures,
      ].join('\n'),
    },
    {
      id: 'jetbrains',
      label: 'JetBrains IDE',
      filename: 'Settings → Editor → Font',
      supportsOpenTypeFeatures: false,
      needsBakedFont: hasExtra,
      code: [
        `Font: ${familyName}`,
        `Size: ${fontSize}`,
        `Line height: ${lineHeight}`,
        `Enable ligatures: ${liga ? 'On' : 'Off'}`,
        ...(hasExtra
          ? [`# Extra tags (${extra.join(', ')}) require a custom baked build`]
          : []),
      ].join('\n'),
    },
    {
      id: 'windows-terminal',
      label: 'Windows Terminal',
      filename: 'settings.json',
      supportsOpenTypeFeatures: false,
      needsBakedFont: hasExtra,
      code: JSON.stringify(
        {
          font: {
            face: familyName,
            size: fontSize,
            weight,
          },
        },
        null,
        2,
      ),
    },
    {
      id: 'css',
      label: 'CSS',
      filename: 'styles.css',
      supportsOpenTypeFeatures: true,
      needsBakedFont: false,
      code: [
        `code, pre {`,
        `  font-family: '${familyName}', ui-monospace, monospace;`,
        `  font-size: ${fontSize}px;`,
        `  font-weight: ${weight};`,
        `  line-height: ${lineHeight};`,
        `  font-feature-settings: ${cssFeatures};`,
        `}`,
      ].join('\n'),
    },
  ]
}

export function buildVerificationText(config: UnifiedFontConfig): string {
  const lines = [
    '0O 1Il => !== -> ===',
    '@ $ & % Q  a g f r',
  ]
  if (config.selection.cjk === 'cn') {
    lines.push('你好，世界！Hello World!  | 构建任务 | 1.24s |')
  } else if (config.selection.cjk === 'tc') {
    lines.push('你好，世界！Hello World!  | 建置任務 | 1.24s |')
  } else if (config.selection.cjk === 'jp') {
    lines.push('こんにちは世界！Hello!    | ビルド中 | 1.24s |')
  } else if (config.selection.cjk === 'kr') {
    lines.push('안녕하세요! Hello World!   | 빌드 중  | 1.24s |')
  }
  if (config.selection.nerdFont !== 'none' || config.selection.cjk !== 'none') {
    lines.push('\uf07b maple-font  \uea68 main  \ueae9 index.ts  \uea85 zsh')
  }
  return lines.join('\n')
}
