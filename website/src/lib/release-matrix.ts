import type { CjkLocale, FontWidth } from '../data/features'

export type ExportFontFormat = 'variable' | 'ttf' | 'otf' | 'woff2'
export type NerdFontVariant = 'none' | 'default' | 'mono' | 'propo'

export const DEFAULT_RELEASE_TAG =
  (import.meta.env.VITE_MAPLE_RELEASE_TAG as string | undefined)?.trim() || 'v8.0-beta.4'

export const REPO_RELEASES_URL = 'https://github.com/subframe7536/maple-font/releases'

export interface ArchiveSelection {
  width: FontWidth
  format: ExportFontFormat
  hinted: boolean
  cjk: CjkLocale
  nerdFont: NerdFontVariant
}

export interface ResolvedReleaseArchive {
  /** Base family prefix used in GitHub Release asset filenames (never pre-baked Normal/NL). */
  baseFamily: string
  /** Exact zip filename published under the GitHub Release. */
  archiveName: string
  /** Direct GitHub Releases download URL (for manual fallback links or proxy substitution). */
  githubUrl: string
  /** Whether the resolved archive matches the selection without needing browser-side overrides. */
  isVariable: boolean
}

const WIDTH_SUFFIX: Record<FontWidth, string> = {
  default: '',
  narrow: 'NR',
  slim: 'SL',
}

const CJK_SUFFIX: Record<Exclude<CjkLocale, 'none'>, string> = {
  cn: 'CN',
  tc: 'TC',
  jp: 'JP',
  kr: 'KR',
}

export function isFullReleaseWidth(width: FontWidth): boolean {
  return width === 'default'
}

export function isNerdFontAllowed(
  variant: NerdFontVariant,
  cjk: CjkLocale,
  width: FontWidth,
): boolean {
  if (cjk !== 'none') {
    return variant === 'default'
  }
  if (variant === 'mono' || variant === 'propo') {
    return isFullReleaseWidth(width)
  }
  return true
}

export function isFormatAllowed(
  format: ExportFontFormat,
  cjk: CjkLocale,
  nerdFont: NerdFontVariant,
  width: FontWidth,
): boolean {
  if (cjk !== 'none') {
    if (format === 'otf' || format === 'woff2') {
      return false
    }
    if (format === 'variable') {
      return isFullReleaseWidth(width)
    }
    return true
  }

  if (nerdFont === 'none') {
    return true
  }
  if (nerdFont === 'default') {
    if (format === 'otf' || format === 'woff2') {
      return false
    }
    if (format === 'variable') {
      return isFullReleaseWidth(width)
    }
    return true
  }
  // NFMono / NFPropo releases are published as static unhinted TTF on default width only.
  return format === 'ttf' && isFullReleaseWidth(width)
}

export function isHintedAllowed(
  cjk: CjkLocale,
  nerdFont: NerdFontVariant,
  format: ExportFontFormat,
  width: FontWidth,
): boolean {
  if (format !== 'ttf') {
    return false
  }
  if (cjk !== 'none') {
    return isFullReleaseWidth(width)
  }
  if (nerdFont === 'default') {
    return true
  }
  if (nerdFont === 'none') {
    return true
  }
  return false
}

/**
 * Clamp an archive selection to a valid combination present in `scripts/task/matrix.py`.
 * Always pulls the default (non-Normal, ligature-enabled) base archive so WASM can
 * freely enable/disable any individual feature or `calt`.
 */
export function normalizeArchiveSelection(input: ArchiveSelection): ArchiveSelection {
  let { width, format, hinted, cjk, nerdFont } = input

  if (!isNerdFontAllowed(nerdFont, cjk, width)) {
    nerdFont = 'default'
  }
  if (!isFormatAllowed(format, cjk, nerdFont, width)) {
    format = 'ttf'
  }
  if (!isHintedAllowed(cjk, nerdFont, format, width)) {
    hinted = false
  }

  return { width, format, hinted, cjk, nerdFont }
}

export function buildReleaseDownloadUrl(
  archiveName: string,
  tag: string = DEFAULT_RELEASE_TAG,
): string {
  return `https://github.com/subframe7536/maple-font/releases/download/${encodeURIComponent(tag)}/${encodeURIComponent(archiveName)}`
}

export function resolveReleaseArchive(
  raw: ArchiveSelection,
  tag: string = DEFAULT_RELEASE_TAG,
): ResolvedReleaseArchive {
  const { width, format, hinted, cjk, nerdFont } = normalizeArchiveSelection(raw)
  const baseFamily = `MapleMono${WIDTH_SUFFIX[width]}`

  let target: string
  if (cjk !== 'none') {
    const locale = CJK_SUFFIX[cjk]
    if (format === 'variable') {
      target = `NF-${locale}-VF`
    } else {
      target = hinted ? `NF-${locale}` : `NF-${locale}-unhinted`
    }
  } else if (nerdFont === 'none') {
    if (format === 'variable') {
      target = 'VF'
    } else if (format === 'otf') {
      target = 'OTF'
    } else if (format === 'woff2') {
      target = 'Woff2'
    } else {
      target = hinted ? 'TTF-AutoHint' : 'TTF'
    }
  } else if (nerdFont === 'default') {
    if (format === 'variable') {
      target = 'NF-VF'
    } else {
      target = hinted ? 'NF' : 'NF-unhinted'
    }
  } else if (nerdFont === 'mono') {
    target = 'NFMono-unhinted'
  } else {
    target = 'NFPropo-unhinted'
  }

  const archiveName = `${baseFamily}-${target}.zip`
  return {
    baseFamily,
    archiveName,
    githubUrl: buildReleaseDownloadUrl(archiveName, tag),
    isVariable: format === 'variable',
  }
}

export function buildOutputBaseName(
  familyName: string,
  normalPreset: boolean,
  ligature: boolean,
  width: FontWidth,
): string {
  const trimmed = familyName.trim() || 'Maple Mono'
  const parts = trimmed
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
  if (trimmed.toLowerCase() === 'maple mono') {
    if (normalPreset) parts.push('Normal')
    if (!ligature) parts.push('NL')
    if (width === 'narrow') parts.push('NR')
    if (width === 'slim') parts.push('SL')
  }
  return parts.join('').replace(/[^A-Za-z0-9._-]/g, '') || 'MapleMono'
}

export function buildOutputFamilyName(
  familyName: string,
  normalPreset: boolean,
  ligature: boolean,
  width: FontWidth,
): string {
  const trimmed = familyName.trim() || 'Maple Mono'
  if (trimmed.toLowerCase() !== 'maple mono') {
    return trimmed
  }
  const parts = ['Maple Mono']
  if (normalPreset) parts.push('Normal')
  if (!ligature) parts.push('NL')
  if (width === 'narrow') parts.push('NR')
  if (width === 'slim') parts.push('SL')
  return parts.join(' ')
}
