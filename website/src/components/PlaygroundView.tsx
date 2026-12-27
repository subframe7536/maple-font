import { Resizable } from 'brace-ui/resizable'
import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createMemo, createSignal, onCleanup } from 'solid-js'

import {
  type CjkLocale,
  type FontFormat,
  type FontWidth,
  NORMAL_PRESET_FEATURES,
  OPENTYPE_FEATURES,
  type OpenTypeFeatureDef,
  toFontFeatureSettings,
  widthFontFamily,
} from '../data/features'
import { PLAYGROUND_SAMPLES } from '../data/samples'
import { useI18n } from '../i18n'
import {
  FONT_PROCESSOR_ISSUE_URL,
  type FontBuildOptions,
  type FontProcessor,
  createStubFontProcessor,
  toBuildCliCommand,
  toBuildConfigJson,
} from '../lib/font-processor'
import {
  DialogContent,
  DialogRoot,
  DialogTrigger,
  PillTab,
  PillTabsList,
  SegmentedControl,
  Select,
  type SelectOption,
  Slider,
  Switch,
  TabsPanel,
  TabsRoot,
} from './ui'

type FeatureFilter = 'all' | 'active' | OpenTypeFeatureDef['category']
type NerdFontVariant = 'none' | 'default' | 'mono' | 'propo'

const VALID_FEATURE_IDS = new Set(OPENTYPE_FEATURES.map((f) => f.id))
const DEFAULT_PLAYGROUND_CODE =
  PLAYGROUND_SAMPLES.find((s) => s.id === 'custom')?.code ?? PLAYGROUND_SAMPLES[0]?.code ?? ''
const NORMAL_SET = new Set<string>(['calt', ...NORMAL_PRESET_FEATURES])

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
  { id: 'ss', labelKey: 'playground.catSs' },
  { id: 'cv-cn', labelKey: 'playground.catCn' },
]

const FORMAT_OPTIONS: readonly SelectOption<FontFormat>[] = [
  { value: 'ttf', label: 'TTF' },
  { value: 'otf', label: 'OTF' },
  { value: 'woff2', label: 'WOFF2' },
]

const CJK_OPTIONS: readonly SelectOption<CjkLocale>[] = [
  { value: 'none', label: 'None' },
  { value: 'cn', label: 'CN (SC)' },
  { value: 'tc', label: 'TC' },
  { value: 'jp', label: 'JP' },
  { value: 'kr', label: 'KR' },
]

const NERD_FONT_OPTIONS: readonly SelectOption<NerdFontVariant>[] = [
  { value: 'default', label: 'NF (Default)' },
  { value: 'mono', label: 'NFMono' },
  { value: 'propo', label: 'NFPropo' },
  { value: 'none', label: 'None' },
]

function isNormalFeatureSet(set: ReadonlySet<string>): boolean {
  if (set.size !== NORMAL_SET.size) {
    return false
  }
  for (const id of NORMAL_SET) {
    if (!set.has(id)) {
      return false
    }
  }
  return true
}

function clamp(num: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, num))
}

function parseFeatureSampleStyle(feat: OpenTypeFeatureDef): JSX.CSSProperties {
  return {
    ...(feat.cnOnly
      ? { 'font-family': '"Maple Preview CN CV", "Maple Mono VF", monospace' }
      : {}),
    'font-feature-settings':
      feat.id === 'calt'
        ? '"calt" 1'
        : feat.category === 'ss'
          ? `"calt" 1, "${feat.id}" 1`
          : `"${feat.id}" 1`,
    'font-variant-ligatures': feat.id === 'calt' || feat.category === 'ss' ? 'contextual' : 'none',
  }
}

interface FeaturesPanelProps {
  query: () => string
  setQuery: (value: string) => void
  filter: () => FeatureFilter
  setFilter: (value: FeatureFilter) => void
  enabledFeatures: () => Set<string>
  italic: () => boolean
  italicNotice: () => string | null
  onEnableItalic: () => void
  onToggleFeature: (feat: OpenTypeFeatureDef) => void
}

function FeaturesPanelContent(props: FeaturesPanelProps): JSX.Element {
  const { t } = useI18n()

  const filteredGroups = createMemo(() => {
    const q = props.query().trim().toLowerCase()
    const currentFilter = props.filter()
    const enabled = props.enabledFeatures()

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
        if (!q) {
          return true
        }
        return (
          feat.id.toLowerCase().includes(q) ||
          feat.label.toLowerCase().includes(q) ||
          feat.sample.toLowerCase().includes(q)
        )
      })
      return { category, items }
    }).filter((group) => group.items.length > 0)
  })

  const activeCount = () => props.enabledFeatures().size
  const showItalicHint = () =>
    !props.italic() &&
    (props.filter() === 'cv-italic' ||
      props.italicNotice() !== null)

  const filterChipClass = (active: boolean) =>
    `shrink-0 cursor-pointer rounded-full border px-2.5 py-1 font-mono text-[11px] transition-colors whitespace-nowrap ${
      active
        ? 'border-[var(--ink)] bg-[var(--ink)] font-medium text-[var(--bg)]'
        : 'border-[var(--border)] bg-[var(--bg)]/60 text-[var(--muted)] hover:(border-[var(--border-strong)] text-[var(--ink)])'
    }`

  return (
    <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Pinned search & category filter bar */}
      <div class="space-y-2.5 border-b border-[var(--border)] p-3.5">
        <div class="relative flex items-center">
          <span class="i-lucide-search pointer-events-none absolute left-3 size-3.5 text-[var(--subtle)]" />
          <input
            type="text"
            value={props.query()}
            onInput={(e) => props.setQuery(e.currentTarget.value)}
            placeholder={t('playground.searchPlaceholder')}
            aria-label={t('playground.searchPlaceholder')}
            class="h-8.5 w-full rounded-[9px] border border-[var(--border)] bg-[var(--bg)]/80 pl-8.5 pr-8 font-mono text-[12px] text-[var(--ink)] outline-none transition-colors placeholder:text-[var(--subtle)] focus:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)])"
          />
          <Show when={props.query()}>
            <button
              type="button"
              onClick={() => props.setQuery('')}
              aria-label="Clear search"
              class="absolute right-2 flex size-5 cursor-pointer items-center justify-center rounded-[5px] text-[var(--subtle)] hover:(bg-[var(--surface-elevated)] text-[var(--ink)])"
            >
              <span class="i-lucide-x size-3" />
            </button>
          </Show>
        </div>

        <div class="flex items-center gap-1.5 overflow-x-auto pb-0.5">
          <button
            type="button"
            onClick={() => props.setFilter('all')}
            class={filterChipClass(props.filter() === 'all')}
          >
            {t('playground.filterAll')} ({OPENTYPE_FEATURES.length})
          </button>
          <button
            type="button"
            onClick={() => props.setFilter('active')}
            class={filterChipClass(props.filter() === 'active')}
          >
            {t('playground.filterActive')} ({activeCount()})
          </button>
          <For each={FEATURE_CATEGORIES}>
            {(cat) => (
              <button
                type="button"
                onClick={() => props.setFilter(cat.id)}
                class={filterChipClass(props.filter() === cat.id)}
              >
                {t(cat.labelKey)}
              </button>
            )}
          </For>
        </div>

        <Show when={showItalicHint()}>
          <div class="flex items-center justify-between gap-2 rounded-[8px] bg-[var(--accent-soft)] px-3 py-1.5 font-mono text-[11px] text-[var(--accent)]">
            <span class="truncate">{t('playground.italicHint')}</span>
            <button
              type="button"
              onClick={props.onEnableItalic}
              class="shrink-0 cursor-pointer font-semibold underline underline-offset-2"
            >
              {t('playground.enableItalic')}
            </button>
          </div>
        </Show>

        <Show when={props.italicNotice() && props.italic()}>
          <div class="rounded-[8px] bg-[var(--diff-normal-bg)] px-3 py-1.5 font-mono text-[11px] text-[var(--diff-normal-ink)]">
            {props.italicNotice()}
          </div>
        </Show>
      </div>

      {/* Scrollable 2-column compact feature grid */}
      <div class="min-h-0 flex-1 space-y-4 overflow-y-auto p-3.5">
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
              <div class="space-y-2">
                <h3 class="px-0.5 font-mono text-[10.5px] font-medium uppercase tracking-[0.06em] text-[var(--subtle)]">
                  {t(group.category.labelKey)}
                </h3>
                <div class="grid grid-cols-[repeat(auto-fill,minmax(176px,1fr))] gap-2">
                  <For each={group.items}>
                    {(feat) => {
                      const active = () => props.enabledFeatures().has(feat.id)
                      return (
                        <button
                          type="button"
                          title={feat.label}
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => props.onToggleFeature(feat)}
                          class={`flex min-w-0 cursor-pointer flex-col gap-2 rounded-[10px] border p-2.5 text-left transition-colors ${
                            active()
                              ? 'border-[var(--accent)]/60 bg-[var(--accent-soft)] text-[var(--ink)]'
                              : 'border-[var(--border)]/80 bg-[var(--bg)]/55 text-[var(--muted)] hover:(border-[var(--border-strong)] bg-[var(--surface-elevated)] text-[var(--ink)])'
                          }`}
                        >
                          <div class="flex w-full items-center justify-between gap-1.5">
                            <div class="flex min-w-0 items-center gap-1.5">
                              <span
                                class={`rounded-[5px] px-1.5 py-0.5 font-mono text-[11px] font-bold leading-none ${
                                  active()
                                    ? 'bg-[var(--accent)] text-white'
                                    : 'bg-[var(--surface-elevated)] text-[var(--muted)]'
                                }`}
                              >
                                {feat.id}
                              </span>
                              <span class="font-mono text-[9.5px] font-medium tabular-nums leading-none text-[var(--subtle)]">
                                {feat.since}
                              </span>
                            </div>
                            <span
                              class={`size-1.5 shrink-0 rounded-full ${
                                active() ? 'bg-[var(--accent)]' : 'bg-[var(--border-strong)]'
                              }`}
                            />
                          </div>
                          <div
                            class={`w-full truncate rounded-[7px] px-2 py-1.5 font-mono text-[14.5px] font-medium leading-[1.3] text-[var(--ink)] ${
                              active() ? 'bg-[var(--bg)]/65' : 'bg-[var(--surface)]/80'
                            } ${feat.italicOnly ? 'italic' : ''}`}
                            style={parseFeatureSampleStyle(feat)}
                          >
                            {feat.sample}
                          </div>
                          <p class="truncate font-mono text-[10px] leading-[1.3] text-[var(--subtle)]">
                            {feat.label}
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
    </div>
  )
}

interface PlaygroundEditorCardProps {
  weight: () => number
  setWeight: (value: number) => void
  fontSize: () => number
  setFontSize: (value: number) => void
  lineHeight: () => number
  setLineHeight: (value: number) => void
  width: () => FontWidth
  setWidth: (value: FontWidth) => void
  italic: () => boolean
  setItalic: (value: boolean) => void
  normalPreset: () => boolean
  onToggleNormal: (checked: boolean) => void
  code: () => string
  setCode: (value: string) => void
  featureSettings: () => string
}

function PlaygroundEditorCard(props: PlaygroundEditorCardProps): JSX.Element {
  const { t } = useI18n()

  return (
    <div class="specimen-card flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Unified typography header */}
      <div class="flex flex-wrap items-center justify-between gap-x-5 gap-y-2.5 border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-4 py-3">
        <div class="flex w-full flex-wrap items-center gap-x-6 gap-y-2">
          <div class="flex min-w-[180px] max-w-[320px] flex-1 items-center gap-2.5">
            <span class="shrink-0 font-mono text-[11.5px] text-[var(--muted)]">
              {t('specimen.weight')}
            </span>
            <Slider
              min={100}
              max={800}
              step={10}
              value={props.weight()}
              onValueChange={props.setWeight}
              ariaLabel={t('specimen.weight')}
              class="min-w-[100px] flex-1"
            />
            <span class="w-8 shrink-0 font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
              {props.weight()}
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
              value={props.fontSize()}
              onValueChange={props.setFontSize}
              ariaLabel={t('playground.size')}
              class="min-w-[100px] flex-1"
            />
            <span class="w-9 shrink-0 font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
              {props.fontSize()}px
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
              value={props.lineHeight()}
              onValueChange={props.setLineHeight}
              ariaLabel={t('playground.lineHeight')}
              class="min-w-[100px] flex-1"
            />
            <span class="w-7 shrink-0 font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
              {props.lineHeight().toFixed(1)}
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
              value={props.width()}
              onValueChange={props.setWidth}
              options={[
                {
                  value: 'default',
                  label: 'Default',
                  style: { 'font-family': widthFontFamily('default') },
                },
                {
                  value: 'narrow',
                  label: 'Narrow',
                  style: { 'font-family': widthFontFamily('narrow') },
                },
                {
                  value: 'slim',
                  label: 'Slim',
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
              value={props.italic() ? 'italic' : 'normal'}
              onValueChange={(val) => props.setItalic(val === 'italic')}
              options={[
                { value: 'normal', label: 'Regular', class: 'not-italic' },
                { value: 'italic', label: 'Italic', class: 'italic' },
              ]}
              class="w-36"
            />
          </div>

          <label class="flex shrink-0 cursor-pointer items-center gap-2.5">
            <span class="font-mono text-[11.5px] text-[var(--muted)]">
              {t('playground.normalPreset')}
            </span>
            <Switch
              checked={props.normalPreset()}
              tone="sage"
              onCheckedChange={props.onToggleNormal}
            />
          </label>
        </div>
      </div>

      <textarea
        value={props.code()}
        onInput={(e) => props.setCode(e.currentTarget.value)}
        spellcheck={false}
        aria-label="Playground code preview"
        class="maple-editor-code min-h-[420px] w-full flex-1 resize-none overflow-y-auto bg-transparent p-5 text-[var(--ink)] outline-none sm:p-6 lg:min-h-0"
        style={{
          'font-family': widthFontFamily(props.width()),
          'font-size': `${props.fontSize()}px`,
          'line-height': String(props.lineHeight()),
          'font-weight': String(props.weight()),
          'font-variation-settings': `"wght" ${props.weight()}`,
          'font-style': props.italic() ? 'italic' : 'normal',
          'font-feature-settings': props.featureSettings(),
        }}
      />
    </div>
  )
}

interface PlaygroundViewProps {
  processor?: FontProcessor
}

export function PlaygroundView(props: PlaygroundViewProps): JSX.Element {
  const { t } = useI18n()
  const processor = props.processor ?? createStubFontProcessor()

  const [weight, setWeight] = createSignal(400)
  const [fontSize, setFontSize] = createSignal(16)
  const [lineHeight, setLineHeight] = createSignal(1.7)
  const [italic, setItalic] = createSignal(false)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [format, setFormat] = createSignal<FontFormat>('ttf')
  const [cjk, setCjk] = createSignal<CjkLocale>('none')
  const [nerdFont, setNerdFont] = createSignal<NerdFontVariant>('default')
  const [enabledFeatures, setEnabledFeatures] = createSignal<Set<string>>(new Set(['calt']))

  const [code, setCode] = createSignal(DEFAULT_PLAYGROUND_CODE)
  const [isDesktop, setIsDesktop] = createSignal(true)
  const [copiedKey, setCopiedKey] = createSignal<string | null>(null)
  const [buildStatus, setBuildStatus] = createSignal<string | null>(null)
  const [featureQuery, setFeatureQuery] = createSignal('')
  const [featureFilter, setFeatureFilter] = createSignal<FeatureFilter>('all')
  const [italicNotice, setItalicNotice] = createSignal<string | null>(null)

  let noticeTimer: number | undefined

  const flashItalicNotice = (msg: string) => {
    setItalicNotice(msg)
    if (noticeTimer !== undefined) {
      window.clearTimeout(noticeTimer)
    }
    noticeTimer = window.setTimeout(() => setItalicNotice(null), 2600)
  }

  onCleanup(() => {
    if (noticeTimer !== undefined) {
      window.clearTimeout(noticeTimer)
    }
  })

  // Track desktop breakpoint so only one editor textarea is mounted at a time.
  createEffect(
    () => true,
    () => {
      if (typeof window === 'undefined') {
        return
      }
      const mq = window.matchMedia('(min-width: 1024px)')
      setIsDesktop(mq.matches)
      const onChange = (ev: MediaQueryListEvent) => setIsDesktop(ev.matches)
      mq.addEventListener('change', onChange)
      onCleanup(() => mq.removeEventListener('change', onChange))
    },
  )

  // Hydrate shareable playground state from URL query params after mount (SSR-safe).
  createEffect(
    () => true,
    () => {
      if (typeof window === 'undefined') {
        return
      }
      const params = new URLSearchParams(window.location.search)
      const w = Number(params.get('w'))
      if (Number.isFinite(w) && w >= 100) {
        setWeight(clamp(Math.round(w / 10) * 10, 100, 800))
      }
      const s = Number(params.get('s'))
      if (Number.isFinite(s) && s > 0) {
        setFontSize(clamp(Math.round(s), 12, 28))
      }
      const lh = Number(params.get('lh'))
      if (Number.isFinite(lh) && lh > 0) {
        setLineHeight(clamp(Math.round(lh * 10) / 10, 1.2, 2.2))
      }
      const wd = params.get('wd')
      if (wd === 'default' || wd === 'narrow' || wd === 'slim') {
        setWidth(wd)
      }
      const i = params.get('i')
      if (i === '1' || i === '0') {
        setItalic(i === '1')
      }
      const fmt = params.get('fmt')
      if (fmt === 'ttf' || fmt === 'otf' || fmt === 'woff2') {
        setFormat(fmt)
      }
      const cjkParam = params.get('cjk')
      if (
        cjkParam === 'none' ||
        cjkParam === 'cn' ||
        cjkParam === 'tc' ||
        cjkParam === 'jp' ||
        cjkParam === 'kr'
      ) {
        setCjk(cjkParam)
      }
      const nfParam = params.get('nf')
      if (nfParam === 'none' || nfParam === 'default' || nfParam === 'mono' || nfParam === 'propo') {
        setNerdFont(nfParam)
      }
      const fParam = params.get('f')
      if (fParam !== null) {
        const parsed = fParam
          .split(',')
          .map((id) => id.trim())
          .filter((id) => VALID_FEATURE_IDS.has(id))
        setEnabledFeatures(new Set(parsed))
      }
    },
  )

  const normalPreset = createMemo(() => isNormalFeatureSet(enabledFeatures()))
  const featureSettings = createMemo(() => toFontFeatureSettings(enabledFeatures()))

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

  const applyNormalToggle = (checked: boolean) => {
    if (checked) {
      setEnabledFeatures(new Set(['calt', ...NORMAL_PRESET_FEATURES]))
    } else {
      setEnabledFeatures(new Set(['calt']))
    }
  }

  const resetAll = () => {
    setWeight(400)
    setFontSize(16)
    setLineHeight(1.7)
    setItalic(false)
    setWidth('default')
    setFormat('ttf')
    setCjk('none')
    setNerdFont('default')
    setEnabledFeatures(new Set(['calt']))
    setFeatureQuery('')
    setFeatureFilter('all')
    if (typeof window !== 'undefined' && window.location.search) {
      window.history.replaceState(null, '', window.location.pathname)
    }
  }

  const buildShareUrl = (): string => {
    const params = new URLSearchParams()
    params.set('w', String(weight()))
    params.set('s', String(fontSize()))
    params.set('lh', lineHeight().toFixed(1))
    params.set('wd', width())
    params.set('i', italic() ? '1' : '0')
    params.set('fmt', format())
    params.set('cjk', cjk())
    params.set('nf', nerdFont())
    params.set('f', Array.from(enabledFeatures()).sort().join(','))
    return `${window.location.origin}${window.location.pathname}?${params.toString()}`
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
    window.history.replaceState(null, '', `?${url.split('?')[1] ?? ''}`)
    await copyText('share', url)
  }

  const buildOptions = createMemo<FontBuildOptions>(() => {
    const current = enabledFeatures()
    const freezeFeatures = Array.from(current).filter((id) => id !== 'calt').sort()
    return {
      normalPreset: normalPreset(),
      width: width(),
      includeItalic: true,
      ligature: current.has('calt'),
      freezeFeatures,
      lineHeight: Number(lineHeight().toFixed(2)),
      format: format(),
      cjk: cjk(),
      nerdFont: nerdFont(),
    }
  })

  const configJson = createMemo(() => toBuildConfigJson(buildOptions()))
  const cliCommand = createMemo(() => toBuildCliCommand(buildOptions()))

  const triggerBuild = async () => {
    try {
      await processor.build(buildOptions())
    } catch {
      setBuildStatus(t('playground.processorPending'))
    }
  }

  const activeCountLabel = () =>
    t('playground.activeCount').replace('{n}', String(enabledFeatures().size))

  return (
    <div class="flex w-full flex-col gap-3 px-4 py-3.5 sm:px-6 lg:h-[calc(100svh-var(--header-height))] lg:overflow-hidden lg:px-7">
      {/* Compact single-row workbench header */}
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex min-w-0 items-center gap-3">
          <span class="size-2 shrink-0 rounded-full bg-[var(--accent)]" />
          <h1 class="m-0 truncate font-mono text-[16px] font-bold tracking-[-0.02em] text-[var(--ink)] sm:text-[18px]">
            {t('playground.title')}
          </h1>
          <span class="hidden rounded-full bg-[var(--surface)] px-2.5 py-0.5 font-mono text-[11px] tabular-nums text-[var(--muted)] sm:inline-flex">
            {activeCountLabel()}
          </span>
        </div>

        <div class="flex w-full flex-wrap items-center gap-1.5 sm:w-auto sm:flex-nowrap sm:gap-2">
          {/* Mobile features drawer trigger */}
          <DialogRoot>
            <DialogTrigger class="pill-secondary h-9 cursor-pointer px-2.5 text-[11px] sm:h-8.5 sm:px-3 sm:text-[12px] lg:hidden">
              <span class="i-lucide-sliders-horizontal text-[13px]" />
              <span>{activeCountLabel()}</span>
            </DialogTrigger>
            <DialogContent
              title={t('playground.featuresTitle')}
              badge={activeCountLabel()}
              class="flex max-h-[86svh] max-w-[520px] flex-col overflow-hidden p-5 sm:p-6"
            >
              <div class="-mx-5 -mb-5 flex min-h-0 flex-1 flex-col overflow-hidden sm:-mx-6 sm:-mb-6">
                <FeaturesPanelContent
                  query={featureQuery}
                  setQuery={setFeatureQuery}
                  filter={featureFilter}
                  setFilter={setFeatureFilter}
                  enabledFeatures={enabledFeatures}
                  italic={italic}
                  italicNotice={italicNotice}
                  onEnableItalic={() => setItalic(true)}
                  onToggleFeature={toggleFeature}
                />
              </div>
            </DialogContent>
          </DialogRoot>

          <button
            type="button"
            onClick={handleShare}
            class="pill-secondary h-9 cursor-pointer px-2.5 text-[11px] sm:h-8.5 sm:px-3.5 sm:text-[12px]"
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
              badge={t('playground.processorBadge')}
            >
              <TabsRoot defaultValue="processor" class="w-full space-y-5">
                <PillTabsList>
                  <PillTab value="processor">{t('playground.tabProcessor')}</PillTab>
                  <PillTab value="config">{t('playground.tabConfig')}</PillTab>
                  <PillTab value="cli">{t('playground.tabCli')}</PillTab>
                </PillTabsList>

                <TabsPanel value="processor" class="space-y-5 [[hidden]]:hidden">
                  <div class="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
                    <Select
                      label={t('playground.format')}
                      value={format()}
                      options={FORMAT_OPTIONS}
                      onChange={setFormat}
                    />
                    <Select
                      label={t('playground.cjk')}
                      value={cjk()}
                      options={CJK_OPTIONS}
                      onChange={setCjk}
                    />
                    <Select
                      label={t('playground.nerdFont')}
                      value={nerdFont()}
                      options={NERD_FONT_OPTIONS}
                      onChange={setNerdFont}
                    />
                  </div>

                  <div class="rounded-[12px] bg-[var(--surface)] p-4">
                    <p class="font-mono text-[12.5px] font-medium text-[var(--ink)]">
                      {t('playground.processorTitle')}
                    </p>
                    <p class="mt-1.5 text-[13px] leading-[1.65] text-[var(--muted)]">
                      {t('playground.processorCopy')}
                    </p>
                    <Show when={buildStatus()}>
                      {(msg) => (
                        <p class="mt-2.5 font-mono text-[11.5px] text-[var(--accent)]">{msg()}</p>
                      )}
                    </Show>
                  </div>

                  <div class="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <a
                      href={FONT_PROCESSOR_ISSUE_URL}
                      target="_blank"
                      rel="noreferrer"
                      class="inline-flex items-center gap-1.5 font-mono text-[12px] text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
                    >
                      <span>{t('playground.processorCta')}</span>
                      <span class="i-lucide-arrow-up-right text-[13px]" />
                    </a>
                    <button
                      type="button"
                      onClick={triggerBuild}
                      class="pill-primary h-9 cursor-pointer px-4 text-[12px]"
                    >
                      <span class="i-lucide-cpu text-[13px]" />
                      <span>{t('playground.buildBtn')}</span>
                    </button>
                  </div>
                </TabsPanel>

                <TabsPanel value="config" class="[[hidden]]:hidden">
                  <div class="relative rounded-[12px] bg-[var(--surface)] p-4">
                    <button
                      type="button"
                      onClick={() => copyText('config', configJson())}
                      class="absolute top-3 right-3 inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-[7px] bg-[var(--surface-elevated)] px-2.5 font-mono text-[11px] text-[var(--muted)] shadow-sm transition-colors hover:text-[var(--ink)]"
                    >
                      <span
                        class={
                          copiedKey() === 'config'
                            ? 'i-lucide-check text-[12px] text-[var(--sage)]'
                            : 'i-lucide-copy text-[12px]'
                        }
                      />
                      <span>
                        {copiedKey() === 'config' ? t('playground.copiedBtn') : t('playground.copyBtn')}
                      </span>
                    </button>
                    <pre class="m-0 max-h-72 overflow-auto pr-20 font-mono text-[12px] leading-[1.65] text-[var(--ink)]">
                      <code>{configJson()}</code>
                    </pre>
                  </div>
                </TabsPanel>

                <TabsPanel value="cli" class="[[hidden]]:hidden">
                  <div class="relative rounded-[12px] bg-[var(--surface)] p-4">
                    <button
                      type="button"
                      onClick={() => copyText('cli', cliCommand())}
                      class="absolute top-3 right-3 inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-[7px] bg-[var(--surface-elevated)] px-2.5 font-mono text-[11px] text-[var(--muted)] shadow-sm transition-colors hover:text-[var(--ink)]"
                    >
                      <span
                        class={
                          copiedKey() === 'cli'
                            ? 'i-lucide-check text-[12px] text-[var(--sage)]'
                            : 'i-lucide-copy text-[12px]'
                        }
                      />
                      <span>
                        {copiedKey() === 'cli' ? t('playground.copiedBtn') : t('playground.copyBtn')}
                      </span>
                    </button>
                    <pre class="m-0 overflow-x-auto pr-20 font-mono text-[12px] leading-[1.65] text-[var(--ink)]">
                      <code>{cliCommand()}</code>
                    </pre>
                  </div>
                </TabsPanel>
              </TabsRoot>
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
              weight={weight}
              setWeight={setWeight}
              fontSize={fontSize}
              setFontSize={setFontSize}
              lineHeight={lineHeight}
              setLineHeight={setLineHeight}
              width={width}
              setWidth={setWidth}
              italic={italic}
              setItalic={setItalic}
              normalPreset={normalPreset}
              onToggleNormal={applyNormalToggle}
              code={code}
              setCode={setCode}
              featureSettings={featureSettings}
            />
          </div>
        }
      >
        <Resizable.Root
          orientation="horizontal"
          defaultValue={{ editor: 68, features: 32 }}
          class="flex min-h-0 w-full flex-1"
        >
          <Resizable.Panel id="editor" min={40} max={80} class="flex min-h-0 min-w-0 flex-col">
            <PlaygroundEditorCard
              weight={weight}
              setWeight={setWeight}
              fontSize={fontSize}
              setFontSize={setFontSize}
              lineHeight={lineHeight}
              setLineHeight={setLineHeight}
              width={width}
              setWidth={setWidth}
              italic={italic}
              setItalic={setItalic}
              normalPreset={normalPreset}
              onToggleNormal={applyNormalToggle}
              code={code}
              setCode={setCode}
              featureSettings={featureSettings}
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
                query={featureQuery}
                setQuery={setFeatureQuery}
                filter={featureFilter}
                setFilter={setFeatureFilter}
                enabledFeatures={enabledFeatures}
                italic={italic}
                italicNotice={italicNotice}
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
