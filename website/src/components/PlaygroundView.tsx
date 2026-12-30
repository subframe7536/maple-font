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
  PillTab,
  PillTabsList,
  SampleCard,
  SampleCardControls,
  SampleCardHeader,
  SegmentedControl,
  Slider,
  TabsRoot,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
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
    ? { '--ff': '"Maple Preview CN CV", "Maple Mono VF", monospace' }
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
      ? { textClass: 'text-xl', gapClass: 'gap-2' }
      : { textClass: 'text-lg', gapClass: 'gap-2' }
  }
  if (len <= 1) return { textClass: 'text-2xl', gapClass: 'gap-1.5' }
  if (len === 2) return { textClass: 'text-xl', gapClass: 'gap-2' }
  if (len === 3) return { textClass: 'text-base', gapClass: 'gap-2' }
  if (len <= 5) return { textClass: 'text-sm', gapClass: 'gap-2.5' }
  return { textClass: 'text-xs', gapClass: 'gap-2' }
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
    'shrink-0 cursor-pointer rounded-full border px-2.5 py-1 font-mono text-xs transition-colors whitespace-nowrap',
    active
      ? 'border-cta-border bg-cta-bg font-medium text-cta-ink'
      : 'border-border bg-bg/60 text-muted hover:(border-border-strong text-ink)',
  ]

  return (
    <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Pinned search & category filter bar */}
      <div class="space-y-2.5 border-b border-border p-3.5">
        <div class="relative flex items-center">
          <span class="i-lucide-search pointer-events-none absolute left-3 text-sm text-subtle" />
          <input
            type="text"
            value={props.query}
            onInput={(e) => props.setQuery(e.currentTarget.value)}
            placeholder={t('playground.searchPlaceholder')}
            aria-label={t('playground.searchPlaceholder')}
            class="h-8 w-full rounded-sm border border-border bg-bg/80 pl-8.5 pr-8 font-mono text-xs text-ink outline-none transition-colors placeholder:text-subtle focus:(border-accent ring-2 ring-accent-soft)"
          />
          <Show when={props.query}>
            <button
              type="button"
              onClick={() => props.setQuery('')}
              aria-label="Clear search"
              class="absolute right-2 flex size-5 cursor-pointer items-center justify-center rounded-xs text-subtle hover:(bg-surface-elevated text-ink)"
            >
              <span class="i-lucide-x text-xs" />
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
              class="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border px-2.5 py-1 font-mono text-xs text-muted transition-colors hover:(border-border-strong text-ink)"
            >
              <span>{categoryLabel()}</span>
              <span
                class={['i-lucide-chevron-down text-xs transition-transform', { 'rotate-180': categoriesOpen() }]}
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
              <div class="py-12 text-center font-mono text-xs text-subtle">
                {t('playground.emptyFeatures')}
              </div>
            }
        >
          <For each={filteredGroups()}>
            {(group) => (
              <div class="space-y-1.5">
                <h3 class="px-0.5 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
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
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            aria-label={`${feat.id}: ${featureLabel(feat)}`}
                            aria-pressed={active() ? 'true' : 'false'}
                            onClick={() => props.onToggleFeature(feat)}
                            class={[
                              'flex min-w-0 cursor-pointer flex-col gap-1.5 rounded-md border p-2 text-left transition-colors',
                              active()
                                ? 'border-accent/60 bg-accent-soft text-ink'
                                : 'border-border/80 bg-bg/55 text-muted hover:(border-border-strong bg-surface-elevated text-ink)',
                            ]}
                          >
                            <div class="flex w-full items-center justify-between gap-1.5">
                              <span
                                class={[
                                  'rounded-xs px-1.5 py-0.5 font-mono text-xs font-bold leading-none',
                                  active()
                                    ? 'bg-cta-bg text-cta-ink'
                                    : 'bg-surface-elevated text-muted',
                                ]}
                              >
                                {feat.id}
                              </span>
                              <span
                                class={[
                                  'size-1.5 shrink-0 rounded-full',
                                  active() ? 'bg-accent' : 'bg-border-strong',
                                ]}
                              />
                            </div>
                            <div
                              aria-hidden="true"
                              class={[
                                'flex h-12 w-full items-center justify-center overflow-hidden rounded-sm border border-dashed px-1.5 transition-colors',
                                sizing.gapClass,
                                active()
                                  ? 'border-accent/45 bg-bg/75'
                                  : 'border-border-strong bg-surface/75',
                              ]}
                            >
                              <span
                                class={[
                                  'shrink-0 whitespace-pre font-mono font-medium leading-none text-ink',
                                  sizing.textClass,
                                  { italic: Boolean(feat.italicOnly) },
                                ]}
                                style={styles.off}
                              >
                                {sampleText}
                              </span>
                              <span
                                class={[
                                  'shrink-0 whitespace-pre font-mono font-medium leading-none text-accent-alt',
                                  sizing.textClass,
                                  { italic: Boolean(feat.italicOnly) },
                                ]}
                                style={styles.on}
                              >
                                {sampleText}
                              </span>
                            </div>
                          </TooltipTrigger>
                          <TooltipContent class="space-y-1">
                            <div class="flex items-center justify-between gap-2">
                              <span class="font-bold">{feat.id}</span>
                              <Show when={feat.since}>
                                <span class="text-bg/70">{feat.since}</span>
                              </Show>
                            </div>
                            <p class="m-0">{featureLabel(feat)}</p>
                          </TooltipContent>
                        </Tooltip>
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
              <div class="pointer-events-auto flex items-center justify-between gap-2 overflow-hidden rounded-sm border border-accent/40 bg-surface-elevated/95 shadow-sm backdrop-blur-sm">
                <div class="flex w-full items-center justify-between gap-2 bg-accent-soft px-3 py-1.5 font-mono text-xs text-accent-ink">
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
              <div class="pointer-events-auto overflow-hidden rounded-sm border border-accent-alt/40 bg-surface-elevated/95 shadow-sm backdrop-blur-sm">
                <div class="bg-diff-normal-bg px-3 py-1.5 font-mono text-xs text-diff-normal-ink">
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

interface TypographyControlsProps {
  weight: number
  setWeight: (value: number) => void
  fontSize: number
  setFontSize: (value: number) => void
  lineHeight: number
  setLineHeight: (value: number) => void
  width: FontWidth
  setWidth: (value: FontWidth) => void
  italic: boolean
  setItalic: (value: boolean) => void
}

function TypographyControlsContent(props: TypographyControlsProps): JSX.Element {
  const { t } = useI18n()

  return (
    <div class="flex w-full flex-col gap-3.5">
      <div class="flex w-full flex-wrap items-center gap-x-6 gap-y-3">
        <div class="flex min-w-[180px] flex-1 items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
            {t('specimen.weight')}
          </span>
          <Slider
            min={100}
            max={800}
            step={10}
            value={props.weight}
            onValueChange={props.setWeight}
            tone="accent"
            ariaLabel={t('specimen.weight')}
            class="min-w-[100px] flex-1"
          />
          <span class="w-8 shrink-0 font-mono text-xs font-semibold tabular-nums text-ink">
            {props.weight}
          </span>
        </div>

        <div class="flex min-w-[180px] flex-1 items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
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
          <span class="w-9 shrink-0 font-mono text-xs font-semibold tabular-nums text-ink">
            {props.fontSize}px
          </span>
        </div>

        <div class="flex min-w-[180px] flex-1 items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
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
          <span class="w-7 shrink-0 font-mono text-xs font-semibold tabular-nums text-ink">
            {props.lineHeight.toFixed(1)}
          </span>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-x-6 gap-y-2.5">
        <div class="flex items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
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
                style: { '--ff': widthFontFamily('default') },
              },
              {
                value: 'narrow',
                label: t('specimen.widthNarrow'),
                style: { '--ff': widthFontFamily('narrow') },
              },
              {
                value: 'slim',
                label: t('specimen.widthSlim'),
                style: { '--ff': widthFontFamily('slim') },
              },
            ]}
            class="w-52"
          />
        </div>

        <div class="flex items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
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
  textPreset: PlaygroundTextPresetId
  onSelectPreset: (preset: PlaygroundTextPresetId) => void
  onShare: () => void
  onReset: () => void
  shareCopied: boolean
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
    <SampleCard class="flex min-h-0 flex-1 flex-col">
      <SampleCardHeader class="shrink-0 flex-nowrap gap-2 px-3 py-2 sm:px-5 sm:py-2.5">
        <div class="min-w-0 flex-1 overflow-x-auto">
          <TabsRoot
            value={props.textPreset}
            onValueChange={(value) => props.onSelectPreset(value as PlaygroundTextPresetId)}
          >
            <PillTabsList>
              <PillTab value="markdown">{t('playground.presetMarkdown')}</PillTab>
              <PillTab value="math">{t('playground.presetMath')}</PillTab>
              <PillTab value="code">{t('playground.presetCode')}</PillTab>
              <PillTab value="features">{t('playground.presetFeatures')}</PillTab>
              <PillTab value="custom">{t('playground.presetCustom')}</PillTab>
            </PillTabsList>
          </TabsRoot>
        </div>

        <div class="flex shrink-0 items-center gap-1 sm:gap-1.5">
          <button
            type="button"
            onClick={props.onShare}
            title={props.shareCopied ? t('playground.sharedBtn') : t('playground.shareBtn')}
            aria-label={props.shareCopied ? t('playground.sharedBtn') : t('playground.shareBtn')}
            class={[
              'inline-flex h-8 cursor-pointer items-center justify-center gap-1.5 rounded-full border px-2 font-mono text-xs transition-colors sm:px-2.5',
              props.shareCopied
                ? 'border-accent-alt/50 bg-accent-alt-soft text-accent-alt'
                : 'border-border bg-surface/75 text-muted hover:(border-border-strong bg-surface text-ink)',
            ]}
          >
            <span class={props.shareCopied ? 'i-lucide-check text-sm' : 'i-lucide-link-2 text-sm'} />
            <span class="hidden sm:inline">
              {props.shareCopied ? t('playground.sharedBtn') : t('playground.shareBtn')}
            </span>
          </button>

          <button
            type="button"
            onClick={props.onReset}
            title={t('playground.reset')}
            aria-label={t('playground.reset')}
            class="inline-flex h-8 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-surface/75 px-2 font-mono text-xs text-muted transition-colors hover:(border-border-strong bg-surface text-ink) sm:px-2.5"
          >
            <span class="i-lucide-rotate-ccw text-sm" />
            <span class="hidden sm:inline">{t('playground.reset')}</span>
          </button>
        </div>
      </SampleCardHeader>

      {/* Desktop inline typography controls */}
      <div class="hidden shrink-0 lg:block">
        <SampleCardControls class="px-5 py-3">
          <TypographyControlsContent
            weight={props.weight}
            setWeight={props.setWeight}
            fontSize={props.fontSize}
            setFontSize={props.setFontSize}
            lineHeight={props.lineHeight}
            setLineHeight={props.setLineHeight}
            width={props.width}
            setWidth={props.setWidth}
            italic={props.italic}
            setItalic={props.setItalic}
          />
        </SampleCardControls>
      </div>

      <LigatureTextarea
        mode="scroll"
        value={props.code}
        onInput={props.setCode}
        placeholder={props.placeholder}
        ariaLabel="Playground code preview"
        containerClass="min-h-0 w-full flex-1"
        class="p-4 sm:p-6"
        style={{
          '--ff': editorFontFamily(),
          'font-size': `${props.fontSize}px`,
          'line-height': String(props.lineHeight),
          'font-weight': String(props.weight),
          'font-variation-settings': `"wght" ${props.weight}`,
          'font-style': props.italic ? 'italic' : 'normal',
          'font-feature-settings': props.featureSettings,
        }}
      />
    </SampleCard>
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
  const [code, setCode] = createSignal<string>(() => defaultSampleForLocale(locale()))
  const [exportOpen, setExportOpen] = createSignal(false)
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

  const handleSelectPreset = (next: PlaygroundTextPresetId) => {
    setTextPreset(next)
    if (next === 'custom') {
      setCode(t('playground.customPlaceholder'))
    } else if (next === 'markdown') {
      setCode(defaultSampleForLocale(locale()))
    } else {
      setCode(PLAYGROUND_TEXT_PRESETS[next])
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

  return (
    <div class="flex h-full min-h-0 w-full flex-col gap-2.5 overflow-hidden px-3 pt-2.5 pb-0 sm:gap-3 sm:px-6 lg:px-7 lg:py-4">
      {/* Workbench header: title + mobile typography summary / desktop Export CTA */}
      <div class="flex shrink-0 items-center justify-between gap-3 py-0.5">
        <div class="flex min-w-0 flex-1 items-center gap-3">
          <div class="playground-title flex shrink-0 items-center gap-2 pl-3 sm:pl-6">
            <span class="size-2 shrink-0 rounded-full bg-accent" />
            <h1 class="m-0 truncate font-mono text-base font-bold tracking-tight text-ink sm:text-lg">
              {t('playground.title')}
            </h1>
          </div>

          <div class="flex min-w-0 flex-1 flex-wrap items-center justify-end gap-x-2.5 gap-y-1 pr-1 font-mono text-xs leading-none tabular-nums text-subtle lg:hidden">
            <span
              class="inline-flex items-center gap-1 whitespace-nowrap"
              title={`${t('specimen.weight')}: ${weight()}`}
              aria-label={`${t('specimen.weight')}: ${weight()}`}
            >
              <span aria-hidden="true" class="i-lucide-bold text-xs text-accent-ink/80" />
              <span class="font-semibold text-accent-ink">{weight()}</span>
            </span>
            <span
              class="inline-flex items-center gap-1 whitespace-nowrap"
              title={`${t('playground.size')}: ${fontSize()}px`}
              aria-label={`${t('playground.size')}: ${fontSize()}px`}
            >
              <span aria-hidden="true" class="i-lucide-a-large-small text-xs text-accent-alt/85" />
              <span class="font-semibold text-accent-alt">{fontSize()}px</span>
            </span>
            <span
              class="inline-flex items-center gap-1 whitespace-nowrap"
              title={`${t('playground.lineHeight')}: ${lineHeight().toFixed(1)}`}
              aria-label={`${t('playground.lineHeight')}: ${lineHeight().toFixed(1)}`}
            >
              <span aria-hidden="true" class="i-lucide-line-height text-xs text-syn-func/85" />
              <span class="font-semibold text-syn-func">{lineHeight().toFixed(1)}</span>
            </span>
            <Show when={italic()}>
              <span
                class="inline-flex items-center text-syn-type"
                title={t('specimen.italic')}
                aria-label={t('specimen.italic')}
              >
                <span aria-hidden="true" class="i-lucide-italic text-xs" />
              </span>
            </Show>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setExportOpen(true)}
          class="pill-primary hidden h-8 shrink-0 cursor-pointer px-4 text-xs lg:inline-flex"
        >
          <span class="i-lucide-hammer text-sm" />
          <span>{t('playground.buildShortBtn')}</span>
        </button>
      </div>

      {/* Shared Export / Build dialog (triggered from desktop header or mobile bottom bar) */}
      <DialogRoot open={exportOpen()} onOpenChange={setExportOpen}>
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
              setCode={setCode}
              textPreset={textPreset()}
              onSelectPreset={handleSelectPreset}
              onShare={handleShare}
              onReset={resetAll}
              shareCopied={copiedKey() === 'share'}
              placeholder={t('playground.customPlaceholder')}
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
              setCode={setCode}
              textPreset={textPreset()}
              onSelectPreset={handleSelectPreset}
              onShare={handleShare}
              onReset={resetAll}
              shareCopied={copiedKey() === 'share'}
              placeholder={t('playground.customPlaceholder')}
              featureSettings={featureSettings()}
            />
          </Resizable.Panel>

          <Resizable.Handle
            aria-label="Resize editor and OpenType features panels"
            class="group relative mx-1 flex w-2.5 shrink-0 cursor-ew-resize items-center justify-center rounded-full outline-none focus-visible:(ring-2 ring-accent)"
          >
            <span
              aria-hidden="true"
              class="h-12 w-[3px] rounded-full bg-border-strong transition-colors duration-150 group-hover:bg-accent group-data-[active]:bg-accent group-data-[dragging]:bg-accent"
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

      {/* Mobile bottom thumb bar */}
      <nav
        aria-label="Playground actions"
        class="-mx-3 mt-0.5 grid shrink-0 grid-cols-3 gap-1 border-t border-border bg-surface-elevated/95 px-2 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] backdrop-blur-md sm:-mx-6 lg:hidden"
      >
        <DialogRoot>
          <DialogTrigger class="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-sm py-1.5 font-mono text-xs text-muted transition-colors hover:(bg-surface text-ink) active:bg-surface">
            <span class="i-lucide-sliders-horizontal text-base" />
            <span class="truncate">{t('playground.controlsBtn')}</span>
          </DialogTrigger>
          <DialogContent
            title={t('playground.controlsBtn')}
            size="features"
          >
            <TypographyControlsContent
              weight={weight()}
              setWeight={setWeight}
              fontSize={fontSize()}
              setFontSize={setFontSize}
              lineHeight={lineHeight()}
              setLineHeight={setLineHeight}
              width={width()}
              setWidth={(nextWidth) => applySelection({ width: nextWidth })}
              italic={italic()}
              setItalic={setItalic}
            />
          </DialogContent>
        </DialogRoot>

        <DialogRoot>
          <DialogTrigger class="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-sm py-1.5 font-mono text-xs text-muted transition-colors hover:(bg-surface text-ink) active:bg-surface">
            <span class="relative inline-flex">
              <span class="i-lucide-sparkles text-base" />
              <Show when={enabledFeatures().size > 0}>
                <span class="absolute -top-1.5 -right-2.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-accent-alt px-1 font-mono text-[10px] font-semibold leading-none tabular-nums text-surface-elevated">
                  {enabledFeatures().size}
                </span>
              </Show>
            </span>
            <span class="truncate">{t('playground.featuresBtn')}</span>
          </DialogTrigger>
          <DialogContent
            title={t('playground.featuresTitle')}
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
          onClick={() => setExportOpen(true)}
          class="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-sm py-1.5 font-mono text-xs font-semibold text-accent-ink transition-colors hover:bg-accent-soft active:bg-accent-soft"
        >
          <span class="i-lucide-hammer text-base" />
          <span class="truncate">{t('playground.buildShortBtn')}</span>
        </button>
      </nav>
    </div>
  )
}
