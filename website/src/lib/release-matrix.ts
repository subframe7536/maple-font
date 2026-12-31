import type { CjkLocale, FontWidth } from '../data/features'
import releaseAssetsSnapshot from '../data/release-assets.json'

export type ExportFontFormat = 'variable' | 'ttf' | 'otf' | 'woff2'
export type NerdFontVariant = 'none' | 'default' | 'mono' | 'propo'
export type FontStylePreset = 'default' | 'normal'
export type ReleaseChannel = 'stable' | 'beta'

export interface ReleaseAssetsManifest {
  tag: string
  channel: ReleaseChannel
  publishedAt: string | null
  htmlUrl: string
  fetchedAt: string | null
  assets: Record<string, number>
}

export const RELEASE_ASSETS = releaseAssetsSnapshot as ReleaseAssetsManifest

export const DEFAULT_RELEASE_TAG =
  (import.meta.env.VITE_MAPLE_RELEASE_TAG as string | undefined)?.trim() ||
  RELEASE_ASSETS.tag

export const REPO_RELEASES_URL = 'https://github.com/subframe7536/maple-font/releases'

export function getReleaseChannel(tag: string = DEFAULT_RELEASE_TAG): ReleaseChannel {
  return /-(alpha|beta|rc)/i.test(tag) ? 'beta' : 'stable'
}

export function getArchiveSizeBytes(archiveName: string): number | null {
  const value = RELEASE_ASSETS.assets[archiveName]
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null
}

export function formatFileSize(bytes: number | null | undefined): string | null {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes <= 0) {
    return null
  }
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }
  if (bytes >= 1024) {
    return `${Math.round(bytes / 1024)} KB`
  }
  return `${bytes} B`
}

export interface ArchiveSelection {
  width: FontWidth
  format: ExportFontFormat
  hinted: boolean
  cjk: CjkLocale
  nerdFont: NerdFontVariant
}

export interface PrebuiltSelection extends ArchiveSelection {
  style: FontStylePreset
  ligature: boolean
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

export interface ResolvedPrebuiltArchive {
  /** Exact zip filename in GitHub Releases. */
  archiveName: string
  /** Direct download URL. */
  githubUrl: string
  /** Exact internal family name inside the font files (`name` table). */
  familyName: string
  /** Release tag used to construct the URL. */
  releaseTag: string
  /** Release stability channel (`stable` or `beta`). */
  channel: ReleaseChannel
  /** Real file size in bytes from CI-fetched release metadata, or null if unavailable. */
  sizeBytes: number | null
  /** Whether this archive exactly matches all requested options without fallback. */
  exactMatch: boolean
  /** True if one or more requested options had to be adjusted to match a published archive. */
  adjusted: boolean
  /** Human-readable reasons when options were adjusted. */
  adjustmentNotes: readonly string[]
  /** Normalized selection actually represented by `archiveName`. */
  normalized: PrebuiltSelection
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

const NF_SYMBOL: Record<Exclude<NerdFontVariant, 'none'>, string> = {
  default: 'NF',
  mono: 'NFM',
  propo: 'NFP',
}

export const RELEASE_PROFILES = [
  { id: 'default', style: 'default' as const, ligature: true, familySuffix: '' },
  { id: 'normal', style: 'normal' as const, ligature: true, familySuffix: 'Normal' },
  { id: 'no-ligature', style: 'default' as const, ligature: false, familySuffix: 'NL' },
  { id: 'normal-no-ligature', style: 'normal' as const, ligature: false, familySuffix: 'NormalNL' },
] as const

export const RELEASE_WIDTHS = [
  { id: 'default' as const, familySuffix: '', fullRelease: true },
  { id: 'narrow' as const, familySuffix: 'NR', fullRelease: false },
  { id: 'slim' as const, familySuffix: 'SL', fullRelease: false },
] as const

const BASE_CORE_TARGETS = ['VF', 'TTF', 'TTF-AutoHint', 'OTF', 'Woff2'] as const
const BASE_NF_COMMON_TARGETS = ['NF', 'NF-unhinted'] as const
const BASE_NF_EXTENDED_TARGETS = ['NF-VF', 'NFMono-unhinted', 'NFPropo-unhinted'] as const
const CJK_FULL_TARGETS = ['VF', 'hinted', 'unhinted'] as const
const CJK_COMPACT_TARGETS = ['unhinted'] as const
const CJK_LOCALES = ['CN', 'TC', 'JP', 'KR'] as const

/**
 * Enumerate every archive filename published by `scripts/task/matrix.py` (176 total).
 */
export function allExpectedReleaseArchives(): string[] {
  const names: string[] = []
  for (const profile of RELEASE_PROFILES) {
    for (const width of RELEASE_WIDTHS) {
      const prefix = `MapleMono${profile.familySuffix}${width.familySuffix}`
      const baseTargets = width.fullRelease
        ? [...BASE_CORE_TARGETS, ...BASE_NF_COMMON_TARGETS, ...BASE_NF_EXTENDED_TARGETS]
        : [...BASE_CORE_TARGETS, ...BASE_NF_COMMON_TARGETS]
      for (const target of baseTargets) {
        names.push(`${prefix}-${target}.zip`)
      }
      const cjkModes = width.fullRelease ? CJK_FULL_TARGETS : CJK_COMPACT_TARGETS
      for (const locale of CJK_LOCALES) {
        for (const mode of cjkModes) {
          if (mode === 'VF') {
            names.push(`${prefix}-NF-${locale}-VF.zip`)
          } else if (mode === 'hinted') {
            names.push(`${prefix}-NF-${locale}.zip`)
          } else {
            names.push(`${prefix}-NF-${locale}-unhinted.zip`)
          }
        }
      }
    }
  }
  return names.sort()
}

const EXPECTED_ARCHIVE_SET = new Set(allExpectedReleaseArchives())

export function isPublishedArchive(archiveName: string): boolean {
  return EXPECTED_ARCHIVE_SET.has(archiveName)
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

/** The source build can make unpublished widths and CJK/NF combinations.
 * NF/CJK derivatives themselves are TTF (static or variable), never OTF/WOFF2.
 * Archive normalization below applies only when locating a downloadable base.
 */
export function normalizeBuildSelection(raw: ArchiveSelection): ArchiveSelection {
  const derivative = raw.cjk !== 'none' || raw.nerdFont !== 'none'
  const format = derivative && (raw.format === 'otf' || raw.format === 'woff2') ? 'ttf' : raw.format
  return { ...raw, format, hinted: format === 'ttf' && raw.hinted }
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

export interface SelectionPreference {
  format: ExportFontFormat
  hinted: boolean
  nerdFont: NerdFontVariant
}

export function resolveEffectiveSelectionWithPreference(
  preferred: SelectionPreference,
  context: {
    width: FontWidth
    cjk: CjkLocale
    nerdFont?: NerdFontVariant
  },
  explicitSource = false,
): ArchiveSelection {
  const raw: ArchiveSelection = {
    width: context.width,
    cjk: context.cjk,
    nerdFont: context.nerdFont ?? preferred.nerdFont,
    format: preferred.format,
    hinted: preferred.hinted,
  }
  return explicitSource ? normalizeBuildSelection(raw) : normalizeArchiveSelection(raw)
}

export function getFormatDisabledReasonKey(
  format: ExportFontFormat,
  cjk: CjkLocale,
  nerdFont: NerdFontVariant,
  width: FontWidth,
): 'compactWidthNoVariableNote' | 'formatLatinOnlyNote' | 'compactWidthLimitsNote' | null {
  if (isFormatAllowed(format, cjk, nerdFont, width)) {
    return null
  }
  if (format === 'variable') {
    return 'compactWidthNoVariableNote'
  }
  if (format === 'otf' || format === 'woff2') {
    return 'formatLatinOnlyNote'
  }
  return 'compactWidthLimitsNote'
}

export function getNerdFontDisabledReasonKey(
  variant: NerdFontVariant,
  cjk: CjkLocale,
  width: FontWidth,
): 'cjkIncludesNfNote' | 'compactWidthNoNfVariantNote' | null {
  if (isNerdFontAllowed(variant, cjk, width)) {
    return null
  }
  if (cjk !== 'none') {
    return 'cjkIncludesNfNote'
  }
  return 'compactWidthNoNfVariantNote'
}

export function buildReleaseDownloadUrl(
  archiveName: string,
  tag: string = DEFAULT_RELEASE_TAG,
): string {
  return `https://github.com/subframe7536/maple-font/releases/download/${encodeURIComponent(tag)}/${encodeURIComponent(archiveName)}`
}

function buildArchiveTargetSuffix(selection: ArchiveSelection): string {
  const { format, hinted, cjk, nerdFont } = selection
  if (cjk !== 'none') {
    const locale = CJK_SUFFIX[cjk]
    if (format === 'variable') {
      return `NF-${locale}-VF`
    }
    return hinted ? `NF-${locale}` : `NF-${locale}-unhinted`
  }
  if (nerdFont === 'none') {
    if (format === 'variable') return 'VF'
    if (format === 'otf') return 'OTF'
    if (format === 'woff2') return 'Woff2'
    return hinted ? 'TTF-AutoHint' : 'TTF'
  }
  if (nerdFont === 'default') {
    if (format === 'variable') return 'NF-VF'
    return hinted ? 'NF' : 'NF-unhinted'
  }
  if (nerdFont === 'mono') {
    return 'NFMono-unhinted'
  }
  return 'NFPropo-unhinted'
}

/**
 * Resolve the un-frozen default-profile base archive consumed by the in-browser WASM patcher.
 */
export function resolveReleaseArchive(
  raw: ArchiveSelection,
  tag: string = DEFAULT_RELEASE_TAG,
): ResolvedReleaseArchive {
  const normalized = normalizeArchiveSelection(raw)
  const baseFamily = `MapleMono${WIDTH_SUFFIX[normalized.width]}`
  const target = buildArchiveTargetSuffix(normalized)
  const archiveName = `${baseFamily}-${target}.zip`
  return {
    baseFamily,
    archiveName,
    githubUrl: buildReleaseDownloadUrl(archiveName, tag),
    isVariable: normalized.format === 'variable',
  }
}

/**
 * Resolve exact internal font family name produced by `scripts/config/resolver.py`,
 * `scripts/pipeline/format/nerd_font/`, and `scripts/pipeline/format/cjk/postprocess.py`.
 */
export function resolveExactFamilyName(options: {
  baseFamily?: string
  style?: FontStylePreset
  normalPreset?: boolean
  ligature?: boolean
  width?: FontWidth
  nerdFont?: NerdFontVariant
  cjk?: CjkLocale
}): string {
  const trimmed = options.baseFamily?.trim() || 'Maple Mono'
  const isNormal = options.style === 'normal' || Boolean(options.normalPreset)
  const ligature = options.ligature !== false
  const width = options.width ?? 'default'
  const cjk = options.cjk ?? 'none'
  const nerdFont = options.nerdFont ?? (cjk !== 'none' ? 'default' : 'none')

  const isDefaultBase = trimmed.toLowerCase() === 'maple mono'
  const parts = isDefaultBase ? ['Maple Mono'] : [trimmed]
  if (isDefaultBase) {
    if (isNormal) parts.push('Normal')
    if (!ligature) parts.push('NL')
    if (width === 'narrow') parts.push('NR')
    if (width === 'slim') parts.push('SL')
  }
  if (nerdFont !== 'none') {
    parts.push(NF_SYMBOL[nerdFont])
  }
  if (cjk !== 'none') {
    parts.push(CJK_SUFFIX[cjk])
  }
  return parts.join(' ')
}

/**
 * Resolve the closest (or exact) prebuilt archive from all 176 published release bundles.
 */
export function resolvePrebuiltArchive(
  raw: PrebuiltSelection,
  tag: string = DEFAULT_RELEASE_TAG,
): ResolvedPrebuiltArchive {
  const adjustmentNotes: string[] = []
  let { width, format, hinted, cjk, nerdFont, style, ligature } = raw

  if (cjk !== 'none' && nerdFont !== 'default') {
    adjustmentNotes.push('cjkIncludesNf')
    nerdFont = 'default'
  }
  if (cjk === 'none' && (nerdFont === 'mono' || nerdFont === 'propo') && !isFullReleaseWidth(width)) {
    adjustmentNotes.push('nfVariantDefaultWidthOnly')
    nerdFont = 'default'
  }
  if (!isFormatAllowed(format, cjk, nerdFont, width)) {
    adjustmentNotes.push('formatAdjustedToTtf')
    format = 'ttf'
  }
  if (raw.hinted && !isHintedAllowed(cjk, nerdFont, format, width)) {
    adjustmentNotes.push('unhintedOnly')
    hinted = false
  }
  if (!raw.hinted && format === 'ttf' && cjk !== 'none' && !isFullReleaseWidth(width)) {
    hinted = false
  }

  const normalized: PrebuiltSelection = { width, format, hinted, cjk, nerdFont, style, ligature }
  const profileSuffix = `${style === 'normal' ? 'Normal' : ''}${ligature ? '' : 'NL'}`
  const prefix = `MapleMono${profileSuffix}${WIDTH_SUFFIX[width]}`
  const target = buildArchiveTargetSuffix(normalized)
  const archiveName = `${prefix}-${target}.zip`
  const channel = getReleaseChannel(tag)
  const sizeBytes = tag === RELEASE_ASSETS.tag ? getArchiveSizeBytes(archiveName) : null
  const familyName = resolveExactFamilyName({
    style,
    ligature,
    width,
    nerdFont,
    cjk,
  })

  return {
    archiveName,
    githubUrl: buildReleaseDownloadUrl(archiveName, tag),
    familyName,
    releaseTag: tag,
    channel,
    sizeBytes,
    exactMatch: adjustmentNotes.length === 0,
    adjusted: adjustmentNotes.length > 0,
    adjustmentNotes,
    normalized,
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
  nerdFont: NerdFontVariant = 'none',
  cjk: CjkLocale = 'none',
): string {
  return resolveExactFamilyName({
    baseFamily: familyName,
    normalPreset,
    ligature,
    width,
    nerdFont,
    cjk,
  })
}
