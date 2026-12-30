import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import {
  CALT_DEPENDENT_CV_IDS,
  COMMON_FEATURE_IDS,
  matchFeatureQuery,
  OPENTYPE_FEATURES,
  type OpenTypeFeatureDef,
} from '../../data/features'
import { useI18n } from '../../i18n'
import { Tooltip, TooltipContent, TooltipTrigger } from '../ui'

export type FeatureFilter = 'common' | 'all' | 'active' | OpenTypeFeatureDef['category']

const COMMON_FEATURE_ORDER = new Map<string, number>(
  COMMON_FEATURE_IDS.map((id, idx) => [id, idx]),
)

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

export interface FeaturesPanelProps {
  query: string
  setQuery: (value: string) => void
  filter: FeatureFilter
  setFilter: (value: FeatureFilter) => void
  enabledFeatures: Set<string>
  italic: boolean
  italicNotice: string | null
  onEnableItalic: () => void
  onToggleFeature: (feat: OpenTypeFeatureDef) => void
  inDialog?: boolean
}

export function FeaturesPanelContent(props: FeaturesPanelProps): JSX.Element {
  const { t } = useI18n()
  const featureLabel = (feat: OpenTypeFeatureDef) => t(`featureLabels.${feat.id}`)

  const filteredGroups = createMemo(() => {
    const q = props.query
    const hasQuery = q.trim().length > 0
    const currentFilter = props.filter
    const enabled = currentFilter === 'active' ? props.enabledFeatures : null

    if (currentFilter === 'common' && !hasQuery) {
      const items = OPENTYPE_FEATURES.filter((feat) => COMMON_FEATURE_ORDER.has(feat.id)).sort(
        (a, b) => (COMMON_FEATURE_ORDER.get(a.id) ?? 0) - (COMMON_FEATURE_ORDER.get(b.id) ?? 0),
      )
      return items.length > 0
        ? [{ id: 'common' as const, label: t('playground.catCommon'), items }]
        : []
    }

    return FEATURE_CATEGORIES.map((category) => {
      if (
        !hasQuery &&
        currentFilter !== 'all' &&
        currentFilter !== 'active' &&
        currentFilter !== 'common' &&
        category.id !== currentFilter
      ) {
        return { id: category.id, label: t(category.labelKey), items: [] as OpenTypeFeatureDef[] }
      }
      const items = OPENTYPE_FEATURES.filter((feat) => {
        if (feat.category !== category.id) return false
        if (enabled && !enabled.has(feat.id)) return false
        return matchFeatureQuery(feat, q, featureLabel(feat))
      })
      return { id: category.id, label: t(category.labelKey), items }
    }).filter((group) => group.items.length > 0)
  })

  const activeCount = createMemo(() => props.enabledFeatures.size)
  const hasActiveItalicFeature = createMemo(() =>
    OPENTYPE_FEATURES.some((feat) => feat.italicOnly && props.enabledFeatures.has(feat.id)),
  )
  const showItalicHint = createMemo(() => hasActiveItalicFeature() && !props.italic)
  const [categoriesOpen, setCategoriesOpen] = createSignal(false)
  const categoryLabel = createMemo(() => {
    const hit = FEATURE_CATEGORIES.find((cat) => cat.id === props.filter)
    return hit ? t(hit.labelKey) : t('playground.categoriesBtn')
  })

  const filterChipClass = (active: boolean) => [
    'shrink-0 cursor-pointer whitespace-nowrap rounded-full border px-2.5 py-1 font-mono text-xs transition-colors',
    active
      ? 'border-transparent bg-accent-alt-soft font-medium text-accent-alt'
      : 'border-border bg-bg/60 text-muted hover:(border-border-strong text-ink)',
  ]

  return (
    <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Pinned search & category filter bar */}
      <div
        class={[
          'shrink-0 space-y-2.5 border-b border-border',
          props.inDialog ? 'px-4 pt-0 pb-3 sm:px-6 sm:pt-0 sm:pb-3.5' : 'p-3.5',
        ]}
      >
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
            <div class="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                aria-pressed={props.filter === 'common' ? 'true' : 'false'}
                onClick={() => props.setFilter('common')}
                class={filterChipClass(props.filter === 'common')}
              >
                {t('playground.catCommon')} ({COMMON_FEATURE_IDS.length})
              </button>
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
            <For each={filteredGroups()} keyed={(group) => group.id}>
              {(group) => (
                <div class="space-y-1.5">
                  <h3 class="px-0.5 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
                    {group().label}
                  </h3>
                  <div class="grid grid-cols-[repeat(auto-fill,minmax(152px,1fr))] gap-2">
                    <For each={group().items}>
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
                                  ? 'border-border/80 bg-accent-soft text-ink'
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
                                    ? 'border-border-strong bg-bg/75'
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
