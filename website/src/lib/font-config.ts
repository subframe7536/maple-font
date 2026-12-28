import {
  type CjkLocale,
  type FontWidth,
  NORMAL_PRESET_FEATURES,
  OPENTYPE_FEATURES,
} from '../data/features'
import type { Locale } from '../i18n'
import { normalizeBuildSelection, type ExportFontFormat, type FontStylePreset, type NerdFontVariant } from './release-matrix'

export type ExportTarget = 'desktop' | 'terminal' | 'web' | 'package' | 'custom'

export interface FontConfigSelection {
  style: FontStylePreset
  width: FontWidth
  cjk: CjkLocale
  nerdFont: NerdFontVariant
  ligature: boolean
}

export interface FontConfigPreview {
  weight: number
  fontSize: number
  lineHeight: number
  italic: boolean
}

export interface FontConfigBuild {
  format: ExportFontFormat
  hinted: boolean
  familyName: string
  fontLineHeight: number
}

export interface UnifiedFontConfig {
  selection: FontConfigSelection
  /** Extra OpenType feature tags beyond `calt` and the Normal preset bundle. */
  extraFeatures: string[]
  preview: FontConfigPreview
  build: FontConfigBuild
  exportTarget: ExportTarget
}

const VALID_FEATURE_IDS = new Set(OPENTYPE_FEATURES.map((f) => f.id))
const NORMAL_SET = new Set<string>(NORMAL_PRESET_FEATURES)
const CUSTOM_DRAFT_KEY = 'maple-font:custom-draft:v1'
const SESSION_CONFIG_KEY = 'maple-font:font-config:v1'

export function localeToDefaultCjk(locale: Locale): CjkLocale {
  if (locale === 'zh-CN') return 'cn'
  if (locale === 'zh-TW') return 'tc'
  if (locale === 'ja') return 'jp'
  if (locale === 'ko') return 'kr'
  return 'none'
}

/**
 * Default recommended configuration per locale.
 * - Always recommends static unhinted TTF (never Variable by default).
 * - `en` defaults to pure Latin `Maple Mono` (static unhinted TTF, no NF, no CJK).
 * - CJK locales default to static unhinted `Maple Mono NF-{CN|TC|JP|KR}`.
 */
export function getRecommendedConfig(locale: Locale): UnifiedFontConfig {
  const cjk = localeToDefaultCjk(locale)
  const isCjk = cjk !== 'none'
  return {
    selection: {
      style: 'default',
      width: 'default',
      cjk,
      nerdFont: isCjk ? 'default' : 'none',
      ligature: true,
    },
    extraFeatures: [],
    preview: {
      weight: 400,
      fontSize: 15,
      lineHeight: 1.65,
      italic: false,
    },
    build: {
      format: 'ttf',
      hinted: false,
      familyName: 'Maple Mono',
      fontLineHeight: 1.0,
    },
    exportTarget: isCjk ? 'terminal' : 'desktop',
  }
}

export function buildEffectiveFeatureSet(config: UnifiedFontConfig): Set<string> {
  const set = new Set<string>()
  if (config.selection.ligature) {
    set.add('calt')
  }
  if (config.selection.style === 'normal') {
    for (const id of NORMAL_PRESET_FEATURES) {
      set.add(id)
    }
  }
  for (const id of config.extraFeatures) {
    if (id !== 'calt' && VALID_FEATURE_IDS.has(id)) {
      set.add(id)
    }
  }
  return set
}

function clamp(num: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, num))
}

export interface PartialFontConfig {
  selection?: Partial<FontConfigSelection>
  extraFeatures?: string[]
  preview?: Partial<FontConfigPreview>
  build?: Partial<FontConfigBuild>
  exportTarget?: ExportTarget
}

export function serializeFontConfigToParams(config: PartialFontConfig): URLSearchParams {
  const params = new URLSearchParams()
  const sel = config.selection
  const prev = config.preview
  const bld = config.build

  if (config.exportTarget) params.set('target', config.exportTarget)
  if (sel?.style === 'normal') params.set('st', 'normal')
  if (sel?.ligature === false) params.set('liga', '0')
  if (sel?.width && sel.width !== 'default') params.set('wd', sel.width)
  if (sel?.cjk && sel.cjk !== 'none') params.set('cjk', sel.cjk)
  if (sel?.nerdFont) params.set('nf', sel.nerdFont)

  if (prev?.weight !== undefined && prev.weight !== 400) {
    params.set('w', String(clamp(Math.round(prev.weight / 10) * 10, 100, 800)))
  }
  // Choose and Playground have different defaults. Keep supplied values explicit.
  if (prev?.fontSize !== undefined) {
    params.set('s', String(clamp(Math.round(prev.fontSize), 12, 28)))
  }
  if (prev?.lineHeight !== undefined) {
    params.set('lh', String(clamp(Math.round(prev.lineHeight * 100) / 100, 1.2, 2.2)))
  }
  if (prev?.italic) params.set('i', '1')

  if (bld?.format) params.set('fmt', bld.format)
  if (bld?.hinted !== undefined) params.set('h', bld.hinted ? '1' : '0')
  if (bld?.fontLineHeight !== undefined && Math.abs(bld.fontLineHeight - 1.0) > 0.001) {
    params.set('flh', clamp(Math.round(bld.fontLineHeight * 20) / 20, 0.8, 1.6).toFixed(2))
  }
  const trimmedName = bld?.familyName?.trim()
  if (trimmedName && trimmedName !== 'Maple Mono') {
    params.set('name', trimmedName)
  }

  if (config.extraFeatures || sel?.style || sel?.ligature !== undefined) {
    const features = new Set<string>()
    if (sel?.ligature !== false) features.add('calt')
    if (sel?.style === 'normal') {
      for (const id of NORMAL_PRESET_FEATURES) features.add(id)
    }
    for (const id of config.extraFeatures ?? []) {
      if (id !== 'calt' && VALID_FEATURE_IDS.has(id)) features.add(id)
    }
    if (features.size > 0 || sel?.ligature === false) {
      params.set('f', Array.from(features).sort().join(','))
    }
  }

  return params
}

// Isolate route config from cosmetic query parameters and query-key order, so
// same-page navigation doesn't reinitialize edits in the wizard or workbench.
export function fontConfigQuery(search: string): string {
  const params = new URLSearchParams(search)
  const result = new URLSearchParams()
  for (const key of ['st', 'liga', 'wd', 'cjk', 'nf', 'w', 's', 'lh', 'flh', 'i', 'fmt', 'h', 'name', 'f', 'target']) {
    const value = params.get(key)
    if (value !== null) result.set(key, key === 'f' ? value.split(',').sort().join(',') : value)
  }
  return result.toString()
}

export function parseFontConfigFromParams(
  params: URLSearchParams,
  fallback: UnifiedFontConfig,
): UnifiedFontConfig {
  const selection: FontConfigSelection = { ...fallback.selection }
  const preview: FontConfigPreview = { ...fallback.preview }
  const build: FontConfigBuild = { ...fallback.build }
  let extraFeatures = [...fallback.extraFeatures]

  const wd = params.get('wd')
  if (wd === 'default' || wd === 'narrow' || wd === 'slim') {
    selection.width = wd
  }
  const cjk = params.get('cjk')
  if (cjk === 'none' || cjk === 'cn' || cjk === 'tc' || cjk === 'jp' || cjk === 'kr') {
    selection.cjk = cjk
    if (cjk !== 'none' && !params.has('nf')) {
      selection.nerdFont = 'default'
    }
  }
  const nf = params.get('nf')
  if (nf === 'none' || nf === 'default' || nf === 'mono' || nf === 'propo') {
    selection.nerdFont = nf
  }
  const st = params.get('st')
  if (st === 'normal' || st === 'default') {
    selection.style = st
  }
  const liga = params.get('liga')
  if (liga === '0' || liga === '1') {
    selection.ligature = liga === '1'
  }

  const fmt = params.get('fmt')
  if (fmt === 'variable' || fmt === 'ttf' || fmt === 'otf' || fmt === 'woff2') {
    build.format = fmt
  }
  const hinted = params.get('h')
  if (hinted === '0' || hinted === '1') {
    build.hinted = hinted === '1'
  }
  const flh = Number(params.get('flh'))
  if (Number.isFinite(flh) && flh > 0) {
    build.fontLineHeight = clamp(Math.round(flh * 20) / 20, 0.8, 1.6)
  }
  const name = params.get('name')?.trim()
  if (name) {
    build.familyName = name
  }

  const w = Number(params.get('w'))
  if (Number.isFinite(w) && w >= 100) {
    preview.weight = clamp(Math.round(w / 10) * 10, 100, 800)
  }
  const s = Number(params.get('s'))
  if (Number.isFinite(s) && s > 0) {
    preview.fontSize = clamp(Math.round(s), 12, 28)
  }
  const lh = Number(params.get('lh'))
  if (Number.isFinite(lh) && lh > 0) {
    preview.lineHeight = clamp(Math.round(lh * 100) / 100, 1.2, 2.2)
  }
  const i = params.get('i')
  if (i === '0' || i === '1') {
    preview.italic = i === '1'
  }

  const f = params.get('f')
  if (f !== null) {
    const parsed = new Set(
      f
        .split(',')
        .map((id) => id.trim())
        .filter((id) => VALID_FEATURE_IDS.has(id)),
    )
    if (!params.has('liga')) {
      selection.ligature = parsed.has('calt')
    }
    parsed.delete('calt')

    const matchesNormal =
      selection.style === 'normal' ||
      (NORMAL_SET.size > 0 && Array.from(NORMAL_SET).every((id) => parsed.has(id)))
    if (matchesNormal && !params.has('st')) {
      selection.style = 'normal'
    }
    if (selection.style === 'normal') {
      for (const id of NORMAL_SET) {
        parsed.delete(id)
      }
    }
    extraFeatures = Array.from(parsed).sort()
  }

  const target = params.get('target')
  const exportTarget = target === 'desktop' || target === 'terminal' || target === 'web' || target === 'package' || target === 'custom'
    ? target : fallback.exportTarget
  const output = normalizeBuildSelection({ ...selection, ...build })
  return {
    selection,
    extraFeatures,
    preview,
    build: { ...build, format: output.format, hinted: output.hinted },
    exportTarget,
  }
}

export function buildHrefWithConfig(basePath: string, config: PartialFontConfig): string {
  const qs = serializeFontConfigToParams(config).toString()
  return qs ? `${basePath}?${qs}` : basePath
}

export function saveSessionConfig(config: UnifiedFontConfig): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(SESSION_CONFIG_KEY, JSON.stringify(config))
  } catch {
    // Ignore storage quota or privacy restrictions.
  }
}

export function loadSessionConfig(): UnifiedFontConfig | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(SESSION_CONFIG_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<UnifiedFontConfig>
    if (!parsed || typeof parsed !== 'object' || !parsed.selection || !parsed.build) {
      return null
    }
    return parsed as UnifiedFontConfig
  } catch {
    return null
  }
}

export function saveCustomTextDraft(text: string): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(CUSTOM_DRAFT_KEY, text)
  } catch {
    // Ignore storage failures.
  }
}

export function loadCustomTextDraft(): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window.sessionStorage.getItem(CUSTOM_DRAFT_KEY)
  } catch {
    return null
  }
}
