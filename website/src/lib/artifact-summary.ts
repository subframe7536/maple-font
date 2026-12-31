import type { CjkLocale, FontWidth } from '../data/features'
import type { AcquisitionPlan } from './acquisition'
import type { UnifiedFontConfig } from './font-config'
import type {
  ExportFontFormat,
  FontStylePreset,
  NerdFontVariant,
  ReleaseChannel,
} from './release-matrix'

export type ArtifactSizeKind = 'prebuilt' | 'base' | 'local' | 'cached' | 'unknown'

export type AdvancedOverrideKey =
  | 'familyName'
  | 'fontLineHeight'
  | 'standardZero'
  | 'legacyThinWeight'
  | 'weightMapping'
  | 'localFile'

export interface ArtifactSummaryData {
  familyName: string
  archiveName: string
  githubUrl: string
  releaseTag: string
  channel: ReleaseChannel
  sizeBytes: number | null
  sizeKind: ArtifactSizeKind
  width: FontWidth
  format: ExportFontFormat
  hinted: boolean
  cjk: CjkLocale
  nerdFont: NerdFontVariant
  ligature: boolean
  style: FontStylePreset
  isVariable: boolean
  modifiedFeatures: readonly string[]
  advancedOverrides: readonly AdvancedOverrideKey[]
  isLargeDownload: boolean
  exactPrebuilt: boolean
}

export interface BuildArtifactSummaryOptions {
  standardZero?: boolean
  legacyThinWeight?: boolean
  hasCustomWeightMapping?: boolean
  localFile?: { name: string; size: number } | null
  isCached?: boolean
}

const LARGE_DOWNLOAD_BYTES = 80 * 1024 * 1024

export function buildArtifactSummary(
  config: UnifiedFontConfig,
  plan: AcquisitionPlan,
  options?: BuildArtifactSummaryOptions,
): ArtifactSummaryData {
  const trimmedName = config.build.familyName.trim()
  const hasNameOverride = trimmedName.length > 0 && trimmedName.toLowerCase() !== 'maple mono'
  const hasLineHeightOverride = Math.abs(config.build.fontLineHeight - 1.0) > 0.001
  const localFile = options?.localFile ?? null
  const isCached = Boolean(options?.isCached && !localFile)

  const advancedOverrides: AdvancedOverrideKey[] = []
  if (hasNameOverride) advancedOverrides.push('familyName')
  if (hasLineHeightOverride) advancedOverrides.push('fontLineHeight')
  if (options?.standardZero) advancedOverrides.push('standardZero')
  if (options?.legacyThinWeight) advancedOverrides.push('legacyThinWeight')
  if (options?.hasCustomWeightMapping) advancedOverrides.push('weightMapping')
  if (localFile) advancedOverrides.push('localFile')

  const modifiedFeatures = [...new Set(config.extraFeatures)].filter((id) => id !== 'calt').sort()

  const baseFamilyName = plan.prebuilt.familyName
  const familyName = hasNameOverride
    ? [
        trimmedName,
        ...(config.selection.nerdFont !== 'none'
          ? [config.selection.nerdFont === 'mono' ? 'NFM' : config.selection.nerdFont === 'propo' ? 'NFP' : 'NF']
          : []),
        ...(config.selection.cjk !== 'none' ? [config.selection.cjk.toUpperCase()] : []),
      ].join(' ')
    : baseFamilyName

  const exactPrebuilt =
    plan.mode === 'prebuilt' &&
    !localFile &&
    modifiedFeatures.length === 0 &&
    advancedOverrides.length === 0

  let sizeBytes: number | null
  let sizeKind: ArtifactSizeKind
  if (localFile) {
    sizeBytes = localFile.size > 0 ? localFile.size : null
    sizeKind = 'local'
  } else if (isCached) {
    sizeBytes = plan.prebuilt.sizeBytes
    sizeKind = 'cached'
  } else if (plan.prebuilt.sizeBytes !== null) {
    sizeBytes = plan.prebuilt.sizeBytes
    sizeKind = exactPrebuilt ? 'prebuilt' : 'base'
  } else {
    sizeBytes = null
    sizeKind = 'unknown'
  }

  const isLargeDownload =
    !localFile && !isCached && sizeBytes !== null && sizeBytes >= LARGE_DOWNLOAD_BYTES

  return {
    familyName,
    archiveName: localFile ? localFile.name : plan.prebuilt.archiveName,
    githubUrl: plan.prebuilt.githubUrl,
    releaseTag: plan.prebuilt.releaseTag,
    channel: plan.prebuilt.channel,
    sizeBytes,
    sizeKind,
    width: config.selection.width,
    format: config.build.format,
    hinted: config.build.hinted,
    cjk: config.selection.cjk,
    nerdFont: config.selection.nerdFont,
    ligature: config.selection.ligature,
    style: config.selection.style,
    isVariable: config.build.format === 'variable',
    modifiedFeatures,
    advancedOverrides,
    isLargeDownload,
    exactPrebuilt,
  }
}

export type ExportPrimaryActionKind =
  | 'exact-download'
  | 'build'
  | 'building'
  | 'retry'
  | 'redownload'
  | 'cli'

export interface ExportPrimaryActionInput {
  mode: AcquisitionPlan['mode']
  hasLocalFile: boolean
  hasOverrides: boolean
  hasExtraFeatures: boolean
  building: boolean
  hasError: boolean
  hasArtifact: boolean
}

export interface ExportPrimaryAction {
  primary: ExportPrimaryActionKind
  showReplaceFile: boolean
  showManualDownload: boolean
  showInlineDropzone: boolean
}

/**
 * Deterministic single-primary-action resolver for the Export dialog.
 * Guarantees exactly one dominant CTA per state (no competing download buttons).
 */
export function resolveExportPrimaryAction(
  input: ExportPrimaryActionInput,
): ExportPrimaryAction {
  if (input.building) {
    return {
      primary: 'building',
      showReplaceFile: false,
      showManualDownload: false,
      showInlineDropzone: false,
    }
  }
  if (input.hasError) {
    return {
      primary: 'retry',
      showReplaceFile: input.hasLocalFile,
      showManualDownload: !input.hasLocalFile,
      showInlineDropzone: true,
    }
  }
  if (input.hasArtifact) {
    return {
      primary: 'redownload',
      showReplaceFile: input.hasLocalFile,
      showManualDownload: false,
      showInlineDropzone: false,
    }
  }
  if (input.mode === 'cli-build' && !input.hasLocalFile) {
    return {
      primary: 'cli',
      showReplaceFile: false,
      showManualDownload: false,
      showInlineDropzone: false,
    }
  }
  const exactPrebuilt =
    input.mode === 'prebuilt' &&
    !input.hasLocalFile &&
    !input.hasOverrides &&
    !input.hasExtraFeatures
  if (exactPrebuilt) {
    return {
      primary: 'exact-download',
      showReplaceFile: false,
      showManualDownload: false,
      showInlineDropzone: false,
    }
  }
  return {
    primary: 'build',
    showReplaceFile: input.hasLocalFile,
    showManualDownload: false,
    showInlineDropzone: false,
  }
}
