import { useLocation, useNavigate } from '@solidjs/router'
import { Resizable } from 'brace-ui/resizable'
import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import {
  CALT_DEPENDENT_CV_IDS,
  cjkFontFamily,
  type CjkLocale,
  type FontWidth,
  matchFeatureQuery,
  NORMAL_PRESET_FEATURES,
  OPENTYPE_FEATURES,
  type OpenTypeFeatureDef,
  toFontFeatureSettings,
  widthFontFamily,
} from '../data/features'
import {
  PLAYGROUND_LOCALIZED_SAMPLES,
  PLAYGROUND_SAMPLES,
  PLAYGROUND_TEXT_PRESETS,
  type PlaygroundTextPresetId,
} from '../data/samples'
import { useI18n } from '../i18n'
import { resolveAcquisitionPlan } from '../lib/acquisition'
import {
  buildEffectiveFeatureSet,
  fontConfigQuery,
  parseFontConfigFromParams,
  serializeFontConfigToParams,
  type UnifiedFontConfig,
} from '../lib/font-config'
import {
  DEFAULT_WEIGHT_MAPPING,
  type FontBuildOptions,
  type FontBuildProgress,
  type FontProcessor,
  toBuildCliCommand,
  toBuildConfigJson,
} from '../lib/font-processor'
import {
  DEFAULT_RELEASE_TAG,
  type ExportFontFormat,
  type NerdFontVariant,
  normalizeArchiveSelection,
  normalizeBuildSelection,
  resolveReleaseArchive,
} from '../lib/release-matrix'
import { createWasmFontProcessor, triggerArtifactDownload } from '../lib/wasm-font-processor'
import { ExportDialogContent } from './ExportDialogContent'
import {
  DialogContent,
  DialogRoot,
  DialogTrigger,
  LigatureTextarea,
  SegmentedControl,
  Slider,
} from './ui'

type FeatureFilter = 'all' | 'active' | OpenTypeFeatureDef['category']

const DEFAULT_PLAYGROUND_CODE =
  PLAYGROUND_SAMPLES.find((s) => s.id === 'custom')?.code ?? PLAYGROUND_SAMPLES[0]?.code ?? ''

const FEATURE_CATEGORIES: ReadonlyArray<{
  id: OpenTypeFeatureDef['category']
  labelKey:
    | 'playground.catCore'
    | 'playground.catCv'
    | 'playground.catItalic'
    | 'playground.catCn'
    | 'playground.catSs'
}> = [
  { id: 'core', labelKey: 'playground.catCore' },
  { id: 'cv', labelKey: 'playground.catCv' },
  { id: 'cv-italic', labelKey: 'playground.catItalic' },
  { id: 'cv-cn', labelKey: 'playground.catCn' },
  { id: 'ss', labelKey: 'playground.catSs' },
]

function parseFeatureCompareStyles(feat: OpenTypeFeatureDef): {
  off: JSX.CSSProperties
  on: JSX.CSSProperties
} {
  const base: JSX.CSSProperties = feat.cnOnly
    ? { 'font-family': '"Maple Preview CN CV", "Maple Mono VF", monospace' }
    : {}
  if (feat.id === 'calt') {
    return {
      off: {
        ...base,
        'font-feature-settings': '"calt" 0',
        'font-variant-ligatures': 'none',
      },
      on: {
        ...base,
        'font-feature-settings': '"calt" 1',
        'font-variant-ligatures': 'contextual',
      },
    }
  }
  const needsCalt = feat.category === 'ss' || CALT_DEPENDENT_CV_IDS.has(feat.id)
  const caltPart = needsCalt ? '"calt" 1, ' : '"calt" 0, '
  const ligatures = needsCalt ? 'contextual' : 'none'
  return {
    off: {
      ...base,
      'font-feature-settings': `${caltPart}"${feat.id}" 0`,
      'font-variant-ligatures': ligatures,
    },
    on: {
      ...base,
      'font-feature-settings': `${caltPart}"${feat.id}" 1`,
      'font-variant-ligatures': ligatures,
    },
  }
}

function compareSampleSizing(text: string): { textClass: string; gapClass: string } {
  const len = Array.from(text).length
  const isWide = /[\u2014\u2026\u2160-\u2188\u2460-\u24ff\u3000-\u303f\uff00-\uffef]/.test(text)
  if (isWide) {
    return len <= 1
      ? { textClass: 'text-[21px]', gapClass: 'gap-2' }
      : { textClass: 'text-[17px]', gapClass: 'gap-2' }
  }
  if (len <= 1) return { textClass: 'text-[24px]', gapClass: 'gap-1.5' }
  if (len === 2) return { textClass: 'text-[20px]', gapClass: 'gap-2' }
  if (len === 3) return { textClass: 'text-[16.5px]', gapClass: 'gap-2' }
  if (len === 4) return { textClass: 'text-[14.5px]', gapClass: 'gap-2.5' }
  if (len === 5) return { textClass: 'text-[13px]', gapClass: 'gap-2.5' }
  return { textClass: 'text-[12px]', gapClass: 'gap-2' }
}

interface FeaturesPanelProps {
  query: string
  setQuery: (value: string) => void
  filter: FeatureFilter
  setFilter: (value: FeatureFilter) => void
  enabledFeatures: Set<string>
  italic: boolean
  italicNotice: string | null
  onEnableItalic: () => void
  onToggleFeature: (feat: OpenTypeFeatureDef) => void
}

function FeaturesPanelContent(props: FeaturesPanelProps): JSX.Element {
  const { t } = useI18n()
  const featureLabel = (feat: OpenTypeFeatureDef) => t(`featureLabels.${feat.id}`)

  const filteredGroups = createMemo(() => {
    const q = props.query
    const currentFilter = props.filter
    const enabled = props.enabledFeatures

    return FEATURE_CATEGORIES.map((category) => {
      if (currentFilter !== 'all' && currentFilter !== 'active' && category.id !== currentFilter) {
        return { category, items: [] as OpenTypeFeatureDef[] }
      }
      const items = OPENTYPE_FEATURES.filter((feat) => {
        if (feat.category !== category.id) {
          return false
        }
        if (currentFilter === 'active' && !enabled.has(feat.id)) {
          return false
        }
        return matchFeatureQuery(feat, q, featureLabel(feat))
      })
      return { category, items }
    }).filter((group) => group.items.length > 0)
  })

  const [categoriesOpen, setCategoriesOpen] = createSignal(false)
  const categoryLabel = () => {
    const chosen = FEATURE_CATEGORIES.find((cat) => cat.id === props.filter)
    return chosen && !categoriesOpen() ? t(chosen.labelKey) : t('playground.categoriesBtn')
  }
  const activeCount = () => props.enabledFeatures.size
  const showItalicHint = () =>
    !props.italic &&
    (props.filter === 'cv-italic' ||
      props.italicNotice !== null)

  const filterChipClass = (active: boolean): JSX.ClassValue => [
    'shrink-0 cursor-pointer rounded-full border px-2.5 py-1 font-mono text-[11px] transition-colors whitespace-nowrap',
    active
      ? 'border-[var(--cta-border)] bg-[var(--cta-bg)] font-medium text-[var(--cta-ink)]'
      : 'border-[var(--border)] bg-[var(--bg)]/60 text-[var(--muted)] hover:(border-[var(--border-strong)] text-[var(--ink)])',
  ]

  return (
    <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Pinned search & category filter bar */}
      <div class="space-y-2.5 border-b border-[var(--border)] p-3.5">
        <div class="relative flex items-center">
          <span class="i-lucide-search pointer-events-none absolute left-3 size-3.5 text-[var(--subtle)]" />
          <input
            type="text"
            value={props.query}
            onInput={(e) => props.setQuery(e.currentTarget.value)}
            placeholder={t('playground.searchPlaceholder')}
            aria-label={t('playground.searchPlaceholder')}
            class="h-8.5 w-full rounded-sm border border-[var(--border)] bg-[var(--bg)]/80 pl-8.5 pr-8 font-mono text-[12px] text-[var(--ink)] outline-none transition-colors placeholder:text-[var(--subtle)] focus:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)])"
          />
          <Show when={props.query}>
            <button
              type="button"
              onClick={() => props.setQuery('')}
              aria-label="Clear search"
              class="absolute right-2 flex size-5 cursor-pointer items-center justify-center rounded-xs text-[var(--subtle)] hover:(bg-[var(--surface-elevated)] text-[var(--ink)])"
            >
              <span class="i-lucide-x size-3" />
            </button>
          </Show>
        </div>

        <div class="space-y-1.5">
          <div class="flex flex-wrap items-center justify-between gap-1.5">
            <div class="flex items-center gap-1.5">
              <button
                type="button"
                aria-pressed={props.filter === 'all' ? 'true' : 'false'}
                onClick={() => props.setFilter('all')}
                class={filterChipClass(props.filter === 'all')}
              >
                {t('playground.filterAll')} ({OPENTYPE_FEATURES.length})
              </button>
              <button
                type="button"
                aria-pressed={props.filter === 'active' ? 'true' : 'false'}
                onClick={() => props.setFilter('active')}
                class={filterChipClass(props.filter === 'active')}
              >
                {t('playground.filterActive')} ({activeCount()})
              </button>
            </div>
            <button
              type="button"
              aria-expanded={categoriesOpen() ? 'true' : 'false'}
              onClick={() => setCategoriesOpen((v) => !v)}
              class="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[var(--border)] px-2.5 py-1 font-mono text-[10.5px] text-[var(--muted)] transition-colors hover:(border-[var(--border-strong)] text-[var(--ink)])"
            >
              <span>{categoryLabel()}</span>
              <span
                class={['i-lucide-chevron-down text-[11px] transition-transform', { 'rotate-180': categoriesOpen() }]}
              />
            </button>
          </div>
          <Show when={categoriesOpen()}>
            <div class="flex flex-wrap items-center gap-1.5 pt-0.5">
              <For each={FEATURE_CATEGORIES}>
                {(cat) => (
                  <button
                    type="button"
                    aria-pressed={props.filter === cat.id ? 'true' : 'false'}
                    onClick={() => props.setFilter(cat.id)}
                    class={filterChipClass(props.filter === cat.id)}
                  >
                    {t(cat.labelKey)}
                  </button>
                )}
              </For>
            </div>
          </Show>
        </div>
      </div>

      {/* Scrollable compact feature comparison grid */}
      <div class="relative flex min-h-0 flex-1 flex-col overflow-hidden">
        <div class="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
          <Show
            when={filteredGroups().length > 0}
            fallback={
              <div class="py-12 text-center font-mono text-[12px] text-[var(--subtle)]">
                {t('playground.emptyFeatures')}
              </div>
            }
        >
          <For each={filteredGroups()}>
            {(group) => (
              <div class="space-y-1.5">
                <h3 class="px-0.5 font-mono text-[10px] font-medium uppercase tracking-[0.08em] text-[var(--subtle)]">
                  {t(group.category.labelKey)}
                </h3>
                <div class="grid grid-cols-[repeat(auto-fill,minmax(152px,1fr))] gap-2">
                  <For each={group.items}>
                    {(feat) => {
                      const active = () => props.enabledFeatures.has(feat.id)
                      const styles = parseFeatureCompareStyles(feat)
                      const sampleText = feat.compareSample ?? feat.sample
                      const sizing = compareSampleSizing(sampleText)
                      return (
                        <button
                          type="button"
                          title={featureLabel(feat)}
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => props.onToggleFeature(feat)}
                          class={[
                            'flex min-w-0 cursor-pointer flex-col gap-1.5 rounded-md border p-2 text-left transition-colors',
                            active()
                              ? 'border-[var(--accent)]/60 bg-[var(--accent-soft)] text-[var(--ink)]'
                              : 'border-[var(--border)]/80 bg-[var(--bg)]/55 text-[var(--muted)] hover:(border-[var(--border-strong)] bg-[var(--surface-elevated)] text-[var(--ink)])',
                          ]}
                        >
                          <div class="flex w-full items-center justify-between gap-1.5">
                            <span
                              class={[
                                'rounded-xs px-1.5 py-0.5 font-mono text-[10.5px] font-bold leading-none',
                                active()
                                  ? 'bg-[var(--cta-bg)] text-[var(--cta-ink)]'
                                  : 'bg-[var(--surface-elevated)] text-[var(--muted)]',
                              ]}
                            >
                              {feat.id}
                            </span>
                            <span
                              class={[
                                'size-1.5 shrink-0 rounded-full',
                                active() ? 'bg-[var(--accent)]' : 'bg-[var(--border-strong)]',
                              ]}
                            />
                          </div>
                          <div
                            aria-hidden="true"
                            class={[
                              'flex h-12 w-full items-center justify-center overflow-hidden rounded-sm border border-dashed px-1.5 transition-colors',
                              sizing.gapClass,
                              active()
                                ? 'border-[var(--accent)]/45 bg-[var(--bg)]/75'
                                : 'border-[var(--border-strong)] bg-[var(--surface)]/75',
                            ]}
                          >
                            <span
                              class={[
                                'shrink-0 whitespace-pre font-mono font-medium leading-none text-[var(--ink)]',
                                sizing.textClass,
                                { italic: Boolean(feat.italicOnly) },
                              ]}
                              style={styles.off}
                            >
                              {sampleText}
                            </span>
                            <span
                              class={[
                                'shrink-0 whitespace-pre font-mono font-medium leading-none text-[var(--sage)]',
                                sizing.textClass,
                                { italic: Boolean(feat.italicOnly) },
                              ]}
                              style={styles.on}
                            >
                              {sampleText}
                            </span>
                          </div>
                          <p class="truncate font-mono text-[10px] leading-[1.25] text-[var(--subtle)]">
                            {featureLabel(feat)}
                          </p>
                        </button>
                      )
                    }}
                  </For>
                </div>
              </div>
            )}
          </For>
          </Show>
        </div>

        <Show when={showItalicHint() || (props.italicNotice && props.italic)}>
          <div
            aria-live="polite"
            class="pointer-events-none absolute inset-x-3 bottom-3 z-10 flex flex-col gap-1.5"
          >
            <Show when={showItalicHint()}>
              <div class="pointer-events-auto flex items-center justify-between gap-2 overflow-hidden rounded-sm border border-[var(--accent)]/40 bg-[var(--surface-elevated)]/95 shadow-sm backdrop-blur-sm">
                <div class="flex w-full items-center justify-between gap-2 bg-[var(--accent-soft)] px-3 py-1.5 font-mono text-[11px] text-[var(--accent)]">
                  <span class="truncate">{t('playground.italicHint')}</span>
                  <button
                    type="button"
                    onClick={props.onEnableItalic}
                    class="shrink-0 cursor-pointer font-semibold underline underline-offset-2"
                  >
                    {t('playground.enableItalic')}
                  </button>
                </div>
              </div>
            </Show>

            <Show when={props.italicNotice && props.italic}>
              <div class="pointer-events-auto overflow-hidden rounded-sm border border-[var(--sage)]/40 bg-[var(--surface-elevated)]/95 shadow-sm backdrop-blur-sm">
                <div class="bg-[var(--diff-normal-bg)] px-3 py-1.5 font-mono text-[11px] text-[var(--diff-normal-ink)]">
                  {props.italicNotice}
                </div>
              </div>
            </Show>
          </div>
        </Show>
      </div>
    </div>
  )
}

interface PlaygroundEditorCardProps {
  weight: number
  setWeight: (value: number) => void
  fontSize: number
  setFontSize: (value: number) => void
  lineHeight: number
  setLineHeight: (value: number) => void
  width: FontWidth
  setWidth: (value: FontWidth) => void
  cjk: CjkLocale
  nerdFont: NerdFontVariant
  italic: boolean
  setItalic: (value: boolean) => void
  code: string
  setCode: (value: string) => void
  placeholder?: string
  featureSettings: string
}

const CJK_REGION_MAP: Record<Exclude<CjkLocale, 'none'>, 'CN' | 'TC' | 'JP' | 'KR'> = {
  cn: 'CN',
  tc: 'TC',
  jp: 'JP',
  kr: 'KR',
}

function PlaygroundEditorCard(props: PlaygroundEditorCardProps): JSX.Element {
  const { t } = useI18n()
  const editorFontFamily = createMemo(() => {
    const nf = props.nerdFont !== 'none' ? '"Maple Preview NF", ' : ''
    const cjk =
      props.cjk !== 'none' ? `${cjkFontFamily(CJK_REGION_MAP[props.cjk], props.width)}, ` : ''
    return `${nf}${cjk}${widthFontFamily(props.width)}`
  })

  return (
    <div class="specimen-card flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Unified typography header */}
      <div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-5 py-4">
        <div class="flex w-full flex-wrap items-center gap-x-6 gap-y-3">
          <div class="flex min-w-[180px] max-w-[320px] flex-1 items-center gap-2.5">
            <span class="shrink-0 font-mono text-[11.5px] text-[var(--muted)]">
              {t('specimen.weight')}
            </span>
            <Slider
              min={100}
              max={800}
              step={10}
              value={props.weight}
              onValueChange={props.setWeight}
              ariaLabel={t('specimen.weight')}
              class="min-w-[100px] flex-1"
            />
            <span class="w-8 shrink-0 font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
              {props.weight}
            </span>
          </div>

          <div class="flex min-w-[180px] max-w-[320px] flex-1 items-center gap-2.5">
            <span class="shrink-0 font-mono text-[11.5px] text-[var(--muted)]">
              {t('playground.size')}
            </span>
            <Slider
              min={12}
              max={28}
              step={1}
              value={props.fontSize}
              onValueChange={props.setFontSize}
              ariaLabel={t('playground.size')}
              class="min-w-[100px] flex-1"
            />
            <span class="w-9 shrink-0 font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
              {props.fontSize}px
            </span>
          </div>

          <div class="flex min-w-[180px] max-w-[320px] flex-1 items-center gap-2.5">
            <span class="shrink-0 font-mono text-[11.5px] text-[var(--muted)]">
              {t('playground.lineHeight')}
            </span>
            <Slider
              min={1.2}
              max={2.2}
              step={0.1}
              value={props.lineHeight}
              onValueChange={props.setLineHeight}
              ariaLabel={t('playground.lineHeight')}
              class="min-w-[100px] flex-1"
            />
            <span class="w-7 shrink-0 font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
              {props.lineHeight.toFixed(1)}
            </span>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-x-6 gap-y-2.5">
          <div class="flex items-center gap-2.5">
            <span class="shrink-0 font-mono text-[11.5px] text-[var(--muted)]">
              {t('playground.width')}
            </span>
            <SegmentedControl<FontWidth>
              ariaLabel={t('playground.width')}
              value={props.width}
              onValueChange={props.setWidth}
              options={[
                {
                  value: 'default',
                  label: t('specimen.widthDefault'),
                  style: { 'font-family': widthFontFamily('default') },
                },
                {
                  value: 'narrow',
                  label: t('specimen.widthNarrow'),
                  style: { 'font-family': widthFontFamily('narrow') },
                },
                {
                  value: 'slim',
                  label: t('specimen.widthSlim'),
                  style: { 'font-family': widthFontFamily('slim') },
                },
              ]}
              class="w-52"
            />
          </div>

          <div class="flex items-center gap-2.5">
            <span class="shrink-0 font-mono text-[11.5px] text-[var(--muted)]">
              {t('playground.italic')}
            </span>
            <SegmentedControl<'normal' | 'italic'>
              ariaLabel={t('playground.italic')}
              value={props.italic ? 'italic' : 'normal'}
              onValueChange={(val) => props.setItalic(val === 'italic')}
              options={[
                { value: 'normal', label: 'Regular', class: 'not-italic' },
                { value: 'italic', label: 'Italic', class: 'italic' },
              ]}
              class="w-36"
            />
          </div>
        </div>
      </div>

      <LigatureTextarea
        mode="scroll"
        value={props.code}
        onInput={props.setCode}
        placeholder={props.placeholder}
        ariaLabel="Playground code preview"
        containerClass="min-h-[420px] w-full flex-1 lg:min-h-0"
        class="p-5 sm:p-6"
        style={{
          'font-family': editorFontFamily(),
          'font-size': `${props.fontSize}px`,
          'line-height': String(props.lineHeight),
          'font-weight': String(props.weight),
          'font-variation-settings': `"wght" ${props.weight}`,
          'font-style': props.italic ? 'italic' : 'normal',
          'font-feature-settings': props.featureSettings,
        }}
      />
    </div>
  )
}

interface PlaygroundViewProps {
  processor?: FontProcessor
}

const PLAYGROUND_DEFAULT_CONFIG: UnifiedFontConfig = {
  selection: {
    style: 'default',
    width: 'default',
    cjk: 'none',
    nerdFont: 'default',
    ligature: true,
  },
  extraFeatures: [],
  preview: {
    weight: 400,
    fontSize: 16,
    lineHeight: 1.7,
    italic: false,
  },
  build: {
    format: 'variable',
    hinted: false,
    familyName: 'Maple Mono',
    fontLineHeight: 1.0,
  },
  exportTarget: 'desktop',
}

export function PlaygroundView(props: PlaygroundViewProps): JSX.Element {
  const { locale, t } = useI18n()
  const location = useLocation()
  const navigate = useNavigate()
  const processor = props.processor ?? createWasmFontProcessor()
  const [hydrated, setHydrated] = createSignal(false)
  onSettled(() => {
    setHydrated(true)
  })

  const defaultSampleForLocale = (loc: string) =>
    PLAYGROUND_LOCALIZED_SAMPLES[loc] ?? PLAYGROUND_LOCALIZED_SAMPLES.en ?? DEFAULT_PLAYGROUND_CODE

  // Reactive URL hydration: wait for client hydration to settle so SSG-prerendered
  // HTML matches cleanly, then explicit URL params take precedence over defaults across
  // SPA navigation, full-URL load, reload, and browser Back/Forward.
  const query = createMemo(() => fontConfigQuery(hydrated() ? location.search : ''))
  const urlConfig = createMemo(() => parseFontConfigFromParams(new URLSearchParams(query()), PLAYGROUND_DEFAULT_CONFIG))

  const [weight, setWeight] = createSignal(() => urlConfig().preview.weight)
  const [fontSize, setFontSize] = createSignal(() => urlConfig().preview.fontSize)
  // Editor CSS line-height (preview only).
  const [lineHeight, setLineHeight] = createSignal(() => urlConfig().preview.lineHeight)
  // Font vertical-metrics multiplier written into patched font tables (`1.0` = default).
  const [fontLineHeight, setFontLineHeight] = createSignal(() => urlConfig().build.fontLineHeight)
  const [italic, setItalic] = createSignal(() => urlConfig().preview.italic)
  const [width, setWidth] = createSignal<FontWidth>(() => urlConfig().selection.width)
  const [format, setFormat] = createSignal<ExportFontFormat>(() => urlConfig().build.format)
  const [hinted, setHinted] = createSignal(() => urlConfig().build.hinted)
  const [cjk, setCjk] = createSignal<CjkLocale>(() => urlConfig().selection.cjk)
  const [nerdFont, setNerdFont] = createSignal<NerdFontVariant>(() => urlConfig().selection.nerdFont)
  const [familyName, setFamilyName] = createSignal(() => urlConfig().build.familyName)
  const [standardZero, setStandardZero] = createSignal(false)
  const [legacyThinWeight, setLegacyThinWeight] = createSignal(false)
  const [weightMapping, setWeightMapping] = createSignal<Record<string, number>>({
    ...DEFAULT_WEIGHT_MAPPING,
  })
  const [releaseTag, setReleaseTag] = createSignal(DEFAULT_RELEASE_TAG)
  const [customMirror, setCustomMirror] = createSignal('')
  const [localFile, setLocalFile] = createSignal<File | null>(null)
  const [enabledFeatures, setEnabledFeatures] = createSignal<Set<string>>(() =>
    buildEffectiveFeatureSet(urlConfig()),
  )

  const [textPreset, setTextPreset] = createSignal<PlaygroundTextPresetId>('markdown')
  const [sampleMode, setSampleMode] = createSignal<'localized' | 'en'>(() =>
    locale() === 'en' ? 'en' : 'localized',
  )
  const [customDraft, setCustomDraft] = createSignal('')
  const code = createMemo(() => {
    const preset = textPreset()
    if (preset === 'custom') return customDraft()
    if (preset === 'markdown') {
      return sampleMode() === 'en' ? defaultSampleForLocale('en') : defaultSampleForLocale(locale())
    }
    return PLAYGROUND_TEXT_PRESETS[preset]
  })
  const [isDesktop, setIsDesktop] = createSignal(true)
  const [copiedKey, setCopiedKey] = createSignal<string | null>(null)
  const [building, setBuilding] = createSignal(false)
  const [buildProgress, setBuildProgress] = createSignal<FontBuildProgress | null>(null)
  const [buildError, setBuildError] = createSignal<string | null>(null)
  const [buildWarnings, setBuildWarnings] = createSignal<readonly string[]>([])
  const [doneSummary, setDoneSummary] = createSignal<string | null>(null)
  const [featureQuery, setFeatureQuery] = createSignal('')
  const [featureFilter, setFeatureFilter] = createSignal<FeatureFilter>('all')
  const [italicNotice, setItalicNotice] = createSignal<string | null>(null)

  let noticeTimer: number | undefined
  let activeAbort: AbortController | null = null

  const applySelection = (partial: {
    width?: FontWidth
    format?: ExportFontFormat
    hinted?: boolean
    cjk?: CjkLocale
    nerdFont?: NerdFontVariant
  }) => {
    // Keep ordinary selector changes on the release defaults; preserve an explicitly
    // requested source-only profile (e.g. CJK without icons) through subsequent edits.
    const raw = {
      width: partial.width ?? width(),
      format: partial.format ?? format(),
      hinted: partial.hinted ?? hinted(),
      cjk: partial.cjk ?? cjk(),
      nerdFont: partial.nerdFont ?? nerdFont(),
    }
    const explicitSource = partial.nerdFont === 'none' || acquisitionPlan().mode === 'cli-build'
    const normalized = explicitSource ? normalizeBuildSelection(raw) : normalizeArchiveSelection(raw)
    setWidth(normalized.width)
    setFormat(normalized.format)
    setHinted(normalized.hinted)
    setCjk(normalized.cjk)
    setNerdFont(normalized.nerdFont)
  }

  const flashItalicNotice = (msg: string) => {
    setItalicNotice(msg)
    if (noticeTimer !== undefined) {
      window.clearTimeout(noticeTimer)
    }
    noticeTimer = window.setTimeout(() => setItalicNotice(null), 2600)
  }

  onSettled(() => () => {
    if (noticeTimer !== undefined) {
      window.clearTimeout(noticeTimer)
    }
    activeAbort?.abort()
  })

  // Track desktop breakpoint so only one editor textarea is mounted at a time.
  onSettled(() => {
    if (typeof window === 'undefined') {
      return
    }
    const mq = window.matchMedia('(min-width: 1024px)')
    setIsDesktop(mq.matches)
    const onChange = (ev: MediaQueryListEvent) => setIsDesktop(ev.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  })

  const handleCodeInput = (value: string) => {
    setCustomDraft(value)
    if (textPreset() !== 'custom') {
      setTextPreset('custom')
    }
  }

  const featureSettings = createMemo(() => toFontFeatureSettings(enabledFeatures()))

  const unifiedConfig = createMemo<UnifiedFontConfig>(() => {
    const current = enabledFeatures()
    const isNorm = NORMAL_PRESET_FEATURES.every((id) => current.has(id))
    const extras = Array.from(current).filter((id) => {
      if (id === 'calt') return false
      if (isNorm && (NORMAL_PRESET_FEATURES as readonly string[]).includes(id)) return false
      return true
    })
    return {
      selection: {
        style: isNorm ? 'normal' : 'default',
        width: width(),
        cjk: cjk(),
        nerdFont: nerdFont(),
        ligature: current.has('calt'),
      },
      extraFeatures: extras.sort(),
      preview: {
        weight: weight(),
        fontSize: fontSize(),
        lineHeight: lineHeight(),
        italic: italic(),
      },
      build: {
        format: format(),
        hinted: hinted(),
        familyName: familyName().trim() || 'Maple Mono',
        fontLineHeight: fontLineHeight(),
      },
      exportTarget: urlConfig().exportTarget,
    }
  })

  const defaultQuery = fontConfigQuery(serializeFontConfigToParams(PLAYGROUND_DEFAULT_CONFIG).toString())

  // Keep the address bar synchronized with Playground configuration edits using replaceState
  // so reloads and copy-pasted URLs reflect the current state without creating history spam.
  createEffect(
    () => (hydrated() ? { cfg: unifiedConfig(), urlCfg: urlConfig(), search: location.search } : null),
    (state) => {
      if (!state) return
      const nextParams = serializeFontConfigToParams(state.cfg)
      const nextQuery = fontConfigQuery(nextParams.toString())
      const urlCfgQuery = fontConfigQuery(serializeFontConfigToParams(state.urlCfg).toString())
      if (nextQuery === urlCfgQuery) return

      const params = new URLSearchParams(state.search)
      for (const key of new URLSearchParams(fontConfigQuery(state.search)).keys()) {
        params.delete(key)
      }
      if (nextQuery !== defaultQuery) {
        for (const [key, value] of nextParams) {
          params.set(key, value)
        }
      }
      const nextSearch = params.toString()
      const currentSearch = state.search.startsWith('?') ? state.search.slice(1) : state.search
      if (nextSearch === currentSearch) return
      navigate(`${location.pathname}${nextSearch ? `?${nextSearch}` : ''}${location.hash}`, {
        replace: true,
        scroll: false,
      })
    },
  )

  const hasCustomWeightMapping = createMemo(() =>
    Object.entries(DEFAULT_WEIGHT_MAPPING).some(([k, v]) => weightMapping()[k] !== v),
  )

  const acquisitionPlan = createMemo(() =>
    resolveAcquisitionPlan(unifiedConfig(), releaseTag().trim() || DEFAULT_RELEASE_TAG, {
      hasAdvancedOverride:
        standardZero() || legacyThinWeight() || hasCustomWeightMapping() || localFile() !== null,
    }),
  )

  const toggleFeature = (feat: OpenTypeFeatureDef) => {
    let turningOn = false
    setEnabledFeatures((prev) => {
      const next = new Set(prev)
      if (next.has(feat.id)) {
        next.delete(feat.id)
      } else {
        next.add(feat.id)
        turningOn = true
      }
      return next
    })
    if (turningOn && feat.italicOnly && !italic()) {
      setItalic(true)
      flashItalicNotice(t('playground.italicAutoEnabled'))
    }
  }

  const resetAll = () => {
    setWeight(400)
    setFontSize(16)
    setLineHeight(1.7)
    setFontLineHeight(1.0)
    setItalic(false)
    applySelection({
      width: 'default',
      format: 'variable',
      hinted: false,
      cjk: 'none',
      nerdFont: 'default',
    })
    setFamilyName('Maple Mono')
    setStandardZero(false)
    setLegacyThinWeight(false)
    setWeightMapping({ ...DEFAULT_WEIGHT_MAPPING })
    setLocalFile(null)
    setEnabledFeatures(new Set(['calt']))
    setFeatureQuery('')
    setFeatureFilter('all')
    setBuildProgress(null)
    setBuildError(null)
    setBuildWarnings([])
    setDoneSummary(null)
    if (location.search) {
      navigate(location.pathname, { replace: true })
    }
  }

  const buildShareUrl = (): string => {
    const params = serializeFontConfigToParams(unifiedConfig())
    const qs = params.toString()
    return qs
      ? `${window.location.origin}${window.location.pathname}?${qs}`
      : `${window.location.origin}${window.location.pathname}`
  }

  const copyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedKey(key)
      window.setTimeout(() => {
        setCopiedKey((curr) => (curr === key ? null : curr))
      }, 1800)
    } catch {
      // Ignore clipboard failures.
    }
  }

  const handleShare = async () => {
    if (typeof window === 'undefined') {
      return
    }
    const url = buildShareUrl()
    await copyText('share', url)
  }

  const resolvedArchive = createMemo(() =>
    resolveReleaseArchive(
      {
        width: width(),
        format: format(),
        hinted: hinted(),
        cjk: cjk(),
        nerdFont: nerdFont(),
      },
      releaseTag().trim() || DEFAULT_RELEASE_TAG,
    ),
  )

  const buildOptions = createMemo<FontBuildOptions>(() => {
    const current = enabledFeatures()
    const freezeFeatures = Array.from(current)
      .filter((id) => id !== 'calt')
      .sort()
    return {
      familyName: familyName().trim() || 'Maple Mono',
      normalPreset: unifiedConfig().selection.style === 'normal',
      width: width(),
      includeItalic: true,
      ligature: current.has('calt'),
      freezeFeatures,
      lineHeight: Number(fontLineHeight().toFixed(2)),
      format: format(),
      hinted: hinted(),
      cjk: cjk(),
      nerdFont: nerdFont(),
      standardZero: standardZero(),
      legacyThinWeightClass: legacyThinWeight(),
      weightMapping: weightMapping(),
      releaseTag: releaseTag().trim() || DEFAULT_RELEASE_TAG,
      customMirror: customMirror().trim() || undefined,
      localFile: localFile(),
    }
  })

  const configJson = createMemo(() => toBuildConfigJson(buildOptions()))
  const cliCommand = createMemo(() => toBuildCliCommand(buildOptions()))

  const handleWeightChange = (key: string, value: number) => {
    setWeightMapping((prev) => ({ ...prev, [key]: value }))
  }

  const triggerBuild = async () => {
    if (building()) {
      return
    }
    activeAbort?.abort()
    const controller = new AbortController()
    activeAbort = controller
    setBuilding(true)
    setBuildError(null)
    setBuildWarnings([])
    setDoneSummary(null)
    setBuildProgress({
      stage: 'loading',
      percent: 2,
      message: t('playground.buildingBtn'),
    })
    try {
      const artifact = await processor.build(
        buildOptions(),
        (prog) => setBuildProgress(prog),
        controller.signal,
      )
      setBuildWarnings(artifact.warnings)
      setDoneSummary(
        t('playground.doneSummary')
          .replace('{file}', artifact.filename)
          .replace('{n}', String(artifact.patchedFiles)),
      )
      triggerArtifactDownload(artifact)
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        setBuildProgress(null)
        return
      }
      const message = error instanceof Error ? error.message : t('playground.processorPending')
      setBuildError(message)
      setBuildProgress({ stage: 'error', percent: 100, message })
    } finally {
      if (activeAbort === controller) {
        activeAbort = null
      }
      setBuilding(false)
    }
  }

  const cancelBuild = () => {
    activeAbort?.abort()
  }

  const activeCountLabel = () =>
    t('playground.activeCount').replace('{n}', String(enabledFeatures().size))

  return (
    <div class="lg:playground-shell-h flex w-full flex-col gap-4 px-5 py-4 sm:px-6 lg:overflow-hidden lg:px-7">
      {/* Compact single-row workbench header */}
      <div class="flex flex-wrap items-center justify-between gap-3 py-0.5">
        <div class="flex min-w-0 flex-wrap items-center gap-3">
          <div class="flex shrink-0 items-center gap-2.5">
            <span class="size-2 shrink-0 rounded-full bg-[var(--accent)]" />
            <h1 class="m-0 truncate font-mono text-[16px] font-bold tracking-[-0.02em] text-[var(--ink)] sm:text-[18px]">
              {t('playground.title')}
            </h1>
          </div>

          <div class="max-w-full overflow-x-auto">
            <SegmentedControl<PlaygroundTextPresetId>
              ariaLabel={t('playground.textPresetLabel')}
              value={textPreset()}
              onValueChange={setTextPreset}
              options={[
                { value: 'markdown', label: t('playground.presetMarkdown') },
                { value: 'math', label: t('playground.presetMath') },
                { value: 'code', label: t('playground.presetCode') },
                { value: 'features', label: t('playground.presetFeatures') },
                { value: 'custom', label: t('playground.presetCustom') },
              ]}
              class="min-w-[408px]"
            />
          </div>
        </div>

        <div class="flex w-full flex-wrap items-center gap-1.5 sm:w-auto sm:flex-nowrap sm:gap-2">
          {/* Explicit sample-text language toggle (distinct from site UI language) */}
          <Show when={locale() !== 'en' && textPreset() === 'markdown'}>
            <button
              type="button"
              onClick={() => {
                const next = sampleMode() === 'localized' ? 'en' : 'localized'
                setSampleMode(next)
              }}
              class="pill-secondary h-9 cursor-pointer px-2.5 text-[11px] sm:h-8.5 sm:px-3 sm:text-[11.5px]"
            >
              <span class="i-lucide-file-code-2 text-[13px]" />
              <span>
                {sampleMode() === 'localized'
                  ? t('playground.sampleLangLocal')
                  : t('playground.sampleLangEn')}
              </span>
            </button>
          </Show>

          {/* Mobile features drawer trigger */}
          <DialogRoot>
            <DialogTrigger class="pill-secondary h-9 cursor-pointer px-2.5 text-[11px] sm:h-8.5 sm:px-3 sm:text-[12px] lg:hidden">
              <span class="i-lucide-sliders-horizontal text-[13px]" />
              <span>{t('playground.featuresBtn')} ({enabledFeatures().size})</span>
            </DialogTrigger>
            <DialogContent
              title={t('playground.featuresTitle')}
              badge={activeCountLabel()}
              size="features"
              class="dialog-max-h flex flex-col overflow-hidden"
            >
              <div class="-mx-5 -mb-5 flex min-h-0 flex-1 flex-col overflow-hidden sm:-mx-6 sm:-mb-6">
                <FeaturesPanelContent
                  query={featureQuery()}
                  setQuery={setFeatureQuery}
                  filter={featureFilter()}
                  setFilter={setFeatureFilter}
                  enabledFeatures={enabledFeatures()}
                  italic={italic()}
                  italicNotice={italicNotice()}
                  onEnableItalic={() => setItalic(true)}
                  onToggleFeature={toggleFeature}
                />
              </div>
            </DialogContent>
          </DialogRoot>

          <button
            type="button"
            onClick={handleShare}
            class="pill-sage h-9 cursor-pointer px-2.5 text-[11px] sm:h-8.5 sm:px-3.5 sm:text-[12px]"
          >
            <span
              class={
                copiedKey() === 'share'
                  ? 'i-lucide-check text-[13px] text-[var(--sage)]'
                  : 'i-lucide-link-2 text-[13px]'
              }
            />
            <span>
              {copiedKey() === 'share' ? t('playground.sharedBtn') : t('playground.shareBtn')}
            </span>
          </button>

          <button
            type="button"
            onClick={resetAll}
            aria-label={t('playground.reset')}
            title={t('playground.reset')}
            class="pill-secondary h-9 cursor-pointer px-2.5 text-[11.5px] sm:h-8.5 sm:px-3.5 sm:text-[12px]"
          >
            <span class="i-lucide-rotate-ccw text-[13px]" />
            <span class="hidden sm:inline">{t('playground.reset')}</span>
          </button>

          <DialogRoot>
            <DialogTrigger class="pill-primary ml-auto h-9 cursor-pointer px-3 text-[11px] sm:ml-0 sm:h-8.5 sm:px-4 sm:text-[12px]">
              <span class="i-lucide-cpu text-[13px]" />
              <span>{t('playground.exportTitle')}</span>
            </DialogTrigger>
            <DialogContent
              title={t('playground.exportTitle')}
              size="export"
            >
              <ExportDialogContent
                width={width()}
                format={format()}
                onFormatChange={(nextFormat) => applySelection({ format: nextFormat })}
                cjk={cjk()}
                onCjkChange={(nextCjk) => applySelection({ cjk: nextCjk })}
                nerdFont={nerdFont()}
                onNerdFontChange={(nextNf) => applySelection({ nerdFont: nextNf })}
                hinted={hinted()}
                setHinted={(nextHinted) => applySelection({ hinted: nextHinted })}
                familyName={familyName()}
                setFamilyName={setFamilyName}
                fontLineHeight={fontLineHeight()}
                setFontLineHeight={setFontLineHeight}
                standardZero={standardZero()}
                setStandardZero={setStandardZero}
                legacyThinWeight={legacyThinWeight()}
                setLegacyThinWeight={setLegacyThinWeight}
                weightMapping={weightMapping()}
                onWeightChange={handleWeightChange}
                onResetWeights={() => setWeightMapping({ ...DEFAULT_WEIGHT_MAPPING })}
                releaseTag={releaseTag()}
                setReleaseTag={setReleaseTag}
                customMirror={customMirror()}
                setCustomMirror={setCustomMirror}
                localFile={localFile()}
                setLocalFile={setLocalFile}
                resolvedArchive={resolvedArchive()}
                unifiedConfig={unifiedConfig()}
                acquisitionPlan={acquisitionPlan()}
                buildOptions={buildOptions()}
                configJson={configJson()}
                cliCommand={cliCommand()}
                copiedKey={copiedKey()}
                onCopy={copyText}
                building={building()}
                progress={buildProgress()}
                buildError={buildError()}
                warnings={buildWarnings()}
                doneSummary={doneSummary()}
                onBuild={triggerBuild}
                onCancel={cancelBuild}
              />
            </DialogContent>
          </DialogRoot>
        </div>
      </div>

      {/* Main full-height resizable split workbench */}
      <Show
        when={isDesktop()}
        fallback={
          <div class="flex min-h-0 flex-1 flex-col">
            <PlaygroundEditorCard
              weight={weight()}
              setWeight={setWeight}
              fontSize={fontSize()}
              setFontSize={setFontSize}
              lineHeight={lineHeight()}
              setLineHeight={setLineHeight}
              width={width()}
              setWidth={(nextWidth) => applySelection({ width: nextWidth })}
              cjk={cjk()}
              nerdFont={nerdFont()}
              italic={italic()}
              setItalic={setItalic}
              code={code()}
              setCode={handleCodeInput}
              placeholder={textPreset() === 'custom' ? t('playground.customPlaceholder') : undefined}
              featureSettings={featureSettings()}
            />
          </div>
        }
      >
        <Resizable.Root
          orientation="horizontal"
          defaultValue={{ editor: 64, features: 36 }}
          class="flex min-h-0 w-full flex-1"
        >
          <Resizable.Panel id="editor" min={40} max={80} class="flex min-h-0 min-w-0 flex-col">
            <PlaygroundEditorCard
              weight={weight()}
              setWeight={setWeight}
              fontSize={fontSize()}
              setFontSize={setFontSize}
              lineHeight={lineHeight()}
              setLineHeight={setLineHeight}
              width={width()}
              setWidth={(nextWidth) => applySelection({ width: nextWidth })}
              cjk={cjk()}
              nerdFont={nerdFont()}
              italic={italic()}
              setItalic={setItalic}
              code={code()}
              setCode={handleCodeInput}
              placeholder={textPreset() === 'custom' ? t('playground.customPlaceholder') : undefined}
              featureSettings={featureSettings()}
            />
          </Resizable.Panel>

          <Resizable.Handle
            aria-label="Resize editor and OpenType features panels"
            class="group relative mx-1 flex w-2.5 shrink-0 cursor-col-resize items-center justify-center rounded-full outline-none focus-visible:(ring-2 ring-[var(--accent)])"
          >
            <span
              aria-hidden="true"
              class="h-12 w-[3px] rounded-full bg-[var(--border-strong)] transition-colors duration-150 group-hover:bg-[var(--accent)] group-data-[active]:bg-[var(--accent)] group-data-[dragging]:bg-[var(--accent)]"
            />
          </Resizable.Handle>

          <Resizable.Panel id="features" min={20} max={60} class="flex min-h-0 min-w-0 flex-col">
            <aside class="specimen-card flex min-h-0 flex-1 flex-col overflow-hidden">
              <FeaturesPanelContent
                query={featureQuery()}
                setQuery={setFeatureQuery}
                filter={featureFilter()}
                setFilter={setFeatureFilter}
                enabledFeatures={enabledFeatures()}
                italic={italic()}
                italicNotice={italicNotice()}
                onEnableItalic={() => setItalic(true)}
                onToggleFeature={toggleFeature}
              />
            </aside>
          </Resizable.Panel>
        </Resizable.Root>
      </Show>
    </div>
  )
}
