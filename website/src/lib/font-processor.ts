import sourceDefaults from '../../../config.json'
import { NORMAL_PRESET_FEATURES, type CjkLocale, type FontWidth } from '../data/features'
import {
  buildOutputBaseName,
  buildOutputFamilyName,
  DEFAULT_RELEASE_TAG,
  type ExportFontFormat,
  type NerdFontVariant,
  normalizeBuildSelection,
  resolveReleaseArchive,
} from './release-matrix'

/**
 * Contract for client-side / worker-based Maple Mono font processing.
 *
 * Patches pre-built GitHub Release fonts in a Web Worker using `maple-font-wasm`
 * (tracked in https://github.com/subframe7536/maple-font/issues/906).
 */
export const FONT_PROCESSOR_ISSUE_URL = 'https://github.com/subframe7536/maple-font/issues/906'

export const DEFAULT_WEIGHT_MAPPING: Readonly<Record<string, number>> = {
  thin: 100,
  extralight: 200,
  light: 300,
  regular: 400,
  medium: 500,
  semibold: 600,
  bold: 700,
  extrabold: 800,
}

export interface CustomTagRule {
  source: string
  target: string
}

export interface FontBuildOptions {
  /** Custom family name override. Defaults to `'Maple Mono'`. */
  familyName: string
  /** Base family style preset (Normal expands to its feature set in WASM). */
  normalPreset: boolean
  /** Width variant: Default (600u), Narrow (550u), or Slim (500u). */
  width: FontWidth
  /** Whether to patch italic variants as well. */
  includeItalic: boolean
  /** Enable/disable OpenType ligatures (`calt`). */
  ligature: boolean
  /** OpenType feature tags to freeze (e.g. `['zero', 'cv01', 'ss08']`). */
  freezeFeatures: readonly string[]
  /** Target font vertical-metrics line-height multiplier (`1.0` = default). */
  lineHeight: number
  /** Output font container format. */
  format: ExportFontFormat
  /** Prefer hinted static TTF release archive when available. */
  hinted: boolean
  /** Optional CJK locale release base. */
  cjk: CjkLocale
  /** Optional Nerd Font icon variant. */
  nerdFont: NerdFontVariant
  /** Swap `zero` and `zero.zero` outlines/metrics before baking feature freezes. */
  standardZero: boolean
  /** Remove built-in `tag_*.liga` lookups from `calt` (and skip `customTags`). */
  removeTagLiga?: boolean
  /** Custom tag ligature rules injected into `calt`. */
  customTags?: readonly CustomTagRule[]
  /** Map Thin (100) / ExtraLight (200) to legacy `OS/2.usWeightClass` values (250 / 275). */
  legacyThinWeightClass: boolean
  /** Optional custom `weight_mapping` overrides (only differing entries need to be passed). */
  weightMapping: Readonly<Record<string, number>>
  /** Release tag used when downloading the base archive. */
  releaseTag?: string
  /** Optional custom CORS proxy prefix or `{url}` template (prepended ahead of built-in mirrors). */
  customMirror?: string
  /** Optional user-provided local Release `.zip` or standalone font file (`.ttf`/`.otf`/`.woff2`). */
  localFile?: File | null
}

export type FontBuildErrorKind =
  | 'network'
  | 'http'
  | 'invalid-zip'
  | 'invalid-file'
  | 'patch'
  | 'package'

export class FontBuildError extends Error {
  readonly kind: FontBuildErrorKind
  readonly technicalDetails: string

  constructor(kind: FontBuildErrorKind, technicalDetails: string) {
    super(technicalDetails)
    this.name = 'FontBuildError'
    this.kind = kind
    this.technicalDetails = technicalDetails
  }
}

export interface FontBuildProgress {
  stage: 'idle' | 'checking' | 'downloading' | 'loading' | 'patching' | 'packaging' | 'done' | 'error'
  /** 0..100 when total size or step count is known; null for indeterminate progress. */
  percent: number | null
  loadedBytes?: number
  totalBytes?: number | null
  mirrorLabel?: string
  mirrorIndex?: number
  mirrorCount?: number
  fromCache?: boolean
  currentFile?: string
  fileIndex?: number
  fileCount?: number
  message: string
}

export interface FontBuildArtifact {
  filename: string
  mimeType: string
  bytes: Uint8Array
  warnings: readonly string[]
  sourceLabel: string
  patchedFiles: number
}

export interface FontProcessorCapabilities {
  ready: boolean
  supportsFreeze: boolean
  supportsCjk: boolean
  supportsNerdFont: boolean
  supportsWoff2: boolean
  trackingIssue: string
}

export interface FontProcessor {
  readonly capabilities: FontProcessorCapabilities
  build(
    options: FontBuildOptions,
    onProgress?: (progress: FontBuildProgress) => void,
    signal?: AbortSignal,
  ): Promise<FontBuildArtifact>
  dispose?: () => void
}

export class FontProcessorNotImplementedError extends Error {
  readonly trackingIssue: string

  constructor(message = 'In-browser font processing is not wired up yet.') {
    super(message)
    this.name = 'FontProcessorNotImplementedError'
    this.trackingIssue = FONT_PROCESSOR_ISSUE_URL
  }
}

/**
 * Fallback placeholder adapter kept for tests or environments without Web Workers/WASM.
 */
export function createStubFontProcessor(): FontProcessor {
  return {
    capabilities: {
      ready: false,
      supportsFreeze: false,
      supportsCjk: false,
      supportsNerdFont: false,
      supportsWoff2: false,
      trackingIssue: FONT_PROCESSOR_ISSUE_URL,
    },
    async build(_options, onProgress) {
      onProgress?.({
        stage: 'error',
        percent: 0,
        message: `Font build pipeline pending (${FONT_PROCESSOR_ISSUE_URL})`,
      })
      throw new FontProcessorNotImplementedError()
    },
  }
}

function buildFeatureFreezeMap(options: FontBuildOptions): Record<string, 'enable' | 'disable'> {
  const freeze: Record<string, 'enable' | 'disable'> = {}
  const sorted = [...new Set(options.freezeFeatures)].filter((id) => id !== 'calt').sort()
  for (const id of sorted) {
    freeze[id] = 'enable'
  }
  return freeze
}

function hasCustomWeightMapping(mapping: Readonly<Record<string, number>>): boolean {
  for (const [key, value] of Object.entries(mapping)) {
    if (DEFAULT_WEIGHT_MAPPING[key] !== value) {
      return true
    }
  }
  return false
}

/**
 * Build the JSON payload consumed by `maple-font-wasm::patch_font`.
 * Omits `moving_rules` so Rust uses its synced default list.
 */
export function toPatchConfigJson(options: FontBuildOptions): string {
  const featureFreeze = buildFeatureFreezeMap(options)
  if (!options.ligature) {
    featureFreeze.calt = 'disable'
  }
  const outputFamily = buildOutputFamilyName(
    options.familyName,
    options.normalPreset,
    options.ligature,
    options.width,
    options.nerdFont,
    options.cjk,
  )
  const payload: Record<string, unknown> = {
    family_name: outputFamily,
    line_height: Number(options.lineHeight.toFixed(2)),
    feature_freeze: featureFreeze,
    standard_zero: options.standardZero,
    legacy_thin_weight_class: options.legacyThinWeightClass,
  }
  if (options.removeTagLiga) {
    payload.remove_tag_liga = true
  }
  if (!options.removeTagLiga && options.customTags && options.customTags.length > 0) {
    payload.custom_tag = options.customTags.map((rule) => ({
      source: rule.source,
      target: rule.target,
    }))
  }
  if (hasCustomWeightMapping(options.weightMapping)) {
    const overrides: Record<string, number> = {}
    for (const [key, value] of Object.entries(options.weightMapping)) {
      if (Number.isFinite(value) && value >= 100 && value <= 900) {
        overrides[key] = Math.round(value)
      }
    }
    payload.weight_mapping = overrides
  }
  return JSON.stringify(payload)
}

function requestedSourceFormat(selection: ReturnType<typeof normalizeBuildSelection>): string {
  return selection.format === 'ttf' && selection.hinted && selection.cjk === 'none' && selection.nerdFont === 'none'
    ? 'ttf-autohint'
    : selection.format
}

/** Build a deterministic `config.json` snippet matching repository schema. */
export function toBuildConfigJson(options: FontBuildOptions): string {
  const normalized = normalizeBuildSelection({
    width: options.width,
    format: options.format,
    hinted: options.hinted,
    cjk: options.cjk,
    nerdFont: options.nerdFont,
  })
  const featureFreeze = buildFeatureFreezeMap(options)
  const weightMapping: Record<string, number> = {
    ...DEFAULT_WEIGHT_MAPPING,
    ...options.weightMapping,
  }
  const config: Record<string, unknown> = {
    // Python has a --normal CLI switch, but no 'normal' JSON property.
    family_name: [options.familyName.trim() || 'Maple Mono', ...(options.normalPreset ? ['Normal'] : [])].join(' '),
    formats: [requestedSourceFormat(normalized)],
    use_hinted: normalized.hinted,
    standard_zero: options.standardZero,
    legacy_thin_weight_class: options.legacyThinWeightClass,
    line_height: Number(options.lineHeight.toFixed(2)),
    width: normalized.width,
    ligature: options.ligature,
    ...(options.removeTagLiga ? { remove_tag_liga: true } : {}),
    ...(options.customTags && options.customTags.length > 0
      ? { custom_tag: options.customTags.map((rule) => ({ source: rule.source, target: rule.target })) }
      : {}),
    feature_freeze: options.normalPreset
      ? { ...Object.fromEntries(NORMAL_PRESET_FEATURES.map((tag) => [tag, 'enable'])), ...featureFreeze }
      : featureFreeze,
    weight_mapping: weightMapping,
    nerd_font: {
      ...sourceDefaults.nerd_font,
      enable: normalized.nerdFont !== 'none',
      mono: normalized.nerdFont === 'mono',
      propo: normalized.nerdFont === 'propo',
      variable: normalized.nerdFont !== 'none' && normalized.format === 'variable',
    },
    cjk: {
      locales: {
        cn: normalized.cjk === 'cn', jp: normalized.cjk === 'jp',
        tc: normalized.cjk === 'tc', kr: normalized.cjk === 'kr', custom: [],
      },
      variable: normalized.cjk !== 'none' && normalized.format === 'variable',
      use_hinted: normalized.cjk !== 'none' && normalized.hinted,
    },
  }
  return JSON.stringify(config, null, 2)
}

/** Build the equivalent `build.py` CLI command for local reproduction. */
export function toBuildCliCommand(options: FontBuildOptions): string {
  const normalized = normalizeBuildSelection({
    width: options.width,
    format: options.format,
    hinted: options.hinted,
    cjk: options.cjk,
    nerdFont: options.nerdFont,
  })
  const args = ['python build.py', '--format', requestedSourceFormat(normalized)]
  if (options.normalPreset) args.push('--normal')
  if (normalized.width !== 'default') {
    args.push('--width', normalized.width)
  }
  if (!options.ligature) args.push('--no-liga')
  if (options.removeTagLiga) args.push('--remove-tag-liga')
  if (options.standardZero) args.push('--standard-zero')
  if (options.legacyThinWeightClass) args.push('--legacy-thin-weight-class')
  if (options.freezeFeatures.length > 0) {
    args.push('--feat', options.freezeFeatures.join(','))
  }
  if (normalized.cjk !== 'none') {
    args.push('--cjk', normalized.cjk)
    if (normalized.format === 'variable') args.push('--cjk-variable')
    args.push(normalized.hinted ? '--cjk-hinted' : '--no-cjk-hinted')
  }
  if (normalized.nerdFont === 'none') {
    args.push('--no-nf')
  } else {
    args.push('--nf')
    if (normalized.nerdFont === 'mono') args.push('--nf-mono')
    if (normalized.nerdFont === 'propo') args.push('--nf-propo')
    if (normalized.format === 'variable') args.push('--nf-variable')
  }
  args.push(normalized.hinted ? '--hinted' : '--no-hinted')
  if (Math.abs(options.lineHeight - 1.0) > 0.001) {
    args.push('--line-height', options.lineHeight.toFixed(2))
  }
  if (
    (options.familyName.trim() && options.familyName.trim() !== 'Maple Mono') ||
    hasCustomWeightMapping(options.weightMapping)
  ) {
    args.push('# set family_name / weight_mapping in config.json')
  }
  return args.join(' ')
}

export function buildOutputArchiveFilename(options: FontBuildOptions): string {
  const resolved = resolveReleaseArchive(
    {
      width: options.width,
      format: options.format,
      hinted: options.hinted,
      cjk: options.cjk,
      nerdFont: options.nerdFont,
    },
    options.releaseTag || DEFAULT_RELEASE_TAG,
  )
  const outBase = buildOutputBaseName(
    options.familyName,
    options.normalPreset,
    options.ligature,
    options.width,
  )
  const suffix = resolved.archiveName.startsWith(resolved.baseFamily)
    ? resolved.archiveName.slice(resolved.baseFamily.length)
    : `-${resolved.archiveName}`
  return `${outBase}${suffix}`
}
