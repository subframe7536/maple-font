import type { UnifiedFontConfig } from './font-config'
import {
  DEFAULT_RELEASE_TAG,
  type ResolvedPrebuiltArchive,
  type ResolvedReleaseArchive,
  resolvePrebuiltArchive,
  resolveReleaseArchive,
} from './release-matrix'

export type AcquisitionMode = 'prebuilt' | 'app-config' | 'browser-build' | 'cli-build'

export interface AcquisitionPlan {
  mode: AcquisitionMode
  prebuilt: ResolvedPrebuiltArchive
  wasmBase: ResolvedReleaseArchive
  /** Extra OpenType feature tags that are NOT baked into the matched prebuilt bundle. */
  remainingFeatures: readonly string[]
  /** True when user customized family name or internal vertical metrics multiplier. */
  hasMetricOrNameOverride: boolean
  /** True when the target app / format can apply `remainingFeatures` via config without baking. */
  canApplyViaAppConfig: boolean
  /** True when the in-browser WASM patcher supports patching the base archive. */
  canBuildInBrowser: boolean
}

const APP_SUPPORTS_FEATURES: Record<UnifiedFontConfig['exportTarget'], boolean> = {
  desktop: true,
  terminal: true,
  web: true,
  package: true,
  custom: false,
}

/**
 * 4-tier acquisition decision tree matching the UX proposal:
 * 1. Exact prebuilt release download (`prebuilt`)
 * 2. Prebuilt download + app-level OpenType config (`app-config`)
 * 3. In-browser WASM build to freeze features/metrics/name (`browser-build`)
 * 4. Local CLI build guidance (`cli-build`)
 */
export interface AcquisitionPlanOptions {
  /** True when user enabled WASM-only build overrides (standardZero, legacyThinWeight, custom weightMapping, or local base file). */
  hasAdvancedOverride?: boolean
}

export function resolveAcquisitionPlan(
  config: UnifiedFontConfig,
  tag: string = DEFAULT_RELEASE_TAG,
  options?: AcquisitionPlanOptions,
): AcquisitionPlan {
  const prebuilt = resolvePrebuiltArchive(
    {
      style: config.selection.style,
      ligature: config.selection.ligature,
      width: config.selection.width,
      cjk: config.selection.cjk,
      nerdFont: config.selection.nerdFont,
      format: config.build.format,
      hinted: config.build.hinted,
    },
    tag,
  )

  const wasmBase = resolveReleaseArchive(
    {
      width: config.selection.width,
      cjk: config.selection.cjk,
      nerdFont: config.selection.nerdFont,
      format: config.build.format,
      hinted: config.build.hinted,
    },
    tag,
  )

  const remainingFeatures = [...new Set(config.extraFeatures)].filter((id) => id !== 'calt').sort()
  const trimmedName = config.build.familyName.trim()
  const hasNameOverride = trimmedName.length > 0 && trimmedName.toLowerCase() !== 'maple mono'
  const hasLineHeightOverride = Math.abs(config.build.fontLineHeight - 1.0) > 0.001
  const hasAdvancedOverride = Boolean(options?.hasAdvancedOverride)
  const hasMetricOrNameOverride = hasNameOverride || hasLineHeightOverride || hasAdvancedOverride
  const canApplyViaAppConfig = APP_SUPPORTS_FEATURES[config.exportTarget]
  const canBuildInBrowser = true

  let mode: AcquisitionMode
  if (!prebuilt.exactMatch && config.selection.cjk !== 'none' && config.selection.nerdFont === 'none') {
    mode = 'cli-build'
  } else if (remainingFeatures.length === 0 && !hasMetricOrNameOverride && prebuilt.exactMatch) {
    mode = 'prebuilt'
  } else if (remainingFeatures.length > 0 && !hasMetricOrNameOverride && canApplyViaAppConfig) {
    mode = 'app-config'
  } else if (canBuildInBrowser) {
    mode = 'browser-build'
  } else {
    mode = 'cli-build'
  }

  return {
    mode,
    prebuilt,
    wasmBase,
    remainingFeatures,
    hasMetricOrNameOverride,
    canApplyViaAppConfig,
    canBuildInBrowser,
  }
}
