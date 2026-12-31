import type { JSX } from '@solidjs/web'
import { Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import { FEATURE_PREVIEW_TABS, PLAYGROUND_LOCALIZED_SAMPLES } from '../data/samples'
import { buildPlaygroundPath, useI18n } from '../i18n'
import { TYPEWRITER_SPEED, TypewriterText } from './TypewriterText'
import {
  BUILTIN_COMPARE_OPTIONS,
  type CompareMode,
  DEFAULT_COMPARE_OPTION,
  DEFAULT_CUSTOM_CODE,
  type FontCompareOption,
  MAPLE_FONT_FAMILY,
  MAPLE_X_HEIGHT,
} from './features/compare-fonts'
import { SplitCompareStage } from './features/SplitCompareStage'
import { isLocalFontAvailable } from '../lib/glyph-coverage'
import {
  type RemoteFontStatus,
  getRemoteFontStatus,
  loadRemoteFont,
} from '../lib/remote-fonts'
import { CodeHighlight } from './CodeHighlight'
import { SampleCard, SampleCardControls, SampleCardHeader, SectionHeader, SegmentedControl, Select, Slider, Switch, Tooltip, TooltipContent, TooltipTrigger } from './ui'

export interface FeaturesSectionProps {
  embedded?: boolean
}

export function FeaturesSection(props: FeaturesSectionProps = {}): JSX.Element {
  const { locale, t } = useI18n()
  let sectionRef: HTMLElement | undefined
  let modeUserPicked = false
  const [stageMeasureEl, setStageMeasureEl] = createSignal<HTMLDivElement | undefined>()

  const [selectedFont, setSelectedFont] = createSignal<FontCompareOption>(DEFAULT_COMPARE_OPTION)
  const [activeTab, setActiveTab] = createSignal('markdown')
  const sampleOptions = createMemo(() => [
    { value: 'custom', label: t('features.customTab') },
    ...FEATURE_PREVIEW_TABS.map(({ id, label }) => ({ value: id, label })),
  ])
  const [customCode, setCustomCode] = createSignal(DEFAULT_CUSTOM_CODE)
  const [mode, setMode] = createSignal<CompareMode>('side')

  onSettled(() => {
    if (typeof window === 'undefined' || modeUserPicked) return
    if (window.matchMedia('(max-width: 767px)').matches) {
      setMode('toggle')
    }
  })

  const selectMode = (next: CompareMode) => {
    modeUserPicked = true
    setMode(next)
  }
  const [toggleShowsOther, setToggleShowsOther] = createSignal(false)
  const [split, setSplit] = createSignal(50)
  const [sectionEntered, setSectionEntered] = createSignal(false)
  const [fontStatuses, setFontStatuses] = createSignal<Record<string, RemoteFontStatus>>({})
  const [matchXHeight, setMatchXHeight] = createSignal(false)
  const [ligatures, setLigatures] = createSignal(true)
  const [wordWrap, setWordWrap] = createSignal(false)
  const [weight, setWeight] = createSignal(400)
  const [stageWidthPx, setStageWidthPx] = createSignal(720)
  const [systemFontMissing, setSystemFontMissing] = createSignal(false)
  const [optionsOpen, setOptionsOpen] = createSignal(false)

  const allOptions = createMemo(() =>
    BUILTIN_COMPARE_OPTIONS.map((opt) => ({
      ...opt,
      style: { '--ff': opt.family } satisfies JSX.CSSProperties,
    })),
  )
  const activeFont = createMemo(() => {
    const current = selectedFont() ?? DEFAULT_COMPARE_OPTION
    return allOptions().find((opt) => opt.value === current.value) ?? {
      ...current,
      style: { '--ff': current.family } satisfies JSX.CSSProperties,
    }
  })

  // Track stage width for dynamic column & wrap stats.
  createEffect(
    () => stageMeasureEl(),
    (el) => {
      if (typeof window === 'undefined' || !el) return
      const update = () => setStageWidthPx(Math.max(220, el.clientWidth - 72))
      update()
      const ro = new ResizeObserver(update)
      ro.observe(el)
      return () => ro.disconnect()
    },
  )

  const setFontStatus = (id: string, status: RemoteFontStatus) => {
    setFontStatuses((prev) => (prev[id] === status ? prev : { ...prev, [id]: status }))
  }

  const ensureFontLoaded = (option: FontCompareOption) => {
    const spec = option.remote
    if (!spec || typeof window === 'undefined') return
    const existing = getRemoteFontStatus(spec.id)
    if (existing === 'loaded') {
      setFontStatus(spec.id, 'loaded')
      return
    }
    setFontStatus(spec.id, 'loading')
    void loadRemoteFont(spec).then((nextStatus) => {
      setFontStatus(spec.id, nextStatus)
    })
  }

  // Probe local system font availability so fallback is never silent.
  createEffect(
    () => activeFont(),
    (opt) => {
      if (typeof window === 'undefined' || !opt.probeName) {
        setSystemFontMissing(false)
        return
      }
      setSystemFontMissing(!isLocalFontAvailable(opt.probeName))
    },
  )

  onSettled(() => {
    if (typeof window === 'undefined' || !sectionRef || sectionEntered()) return
    const el = sectionRef
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setSectionEntered(true)
          observer.disconnect()
        }
      },
      { threshold: 0.01, rootMargin: '240px 0px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  })

  createEffect(
    () => [sectionEntered(), activeFont()] as const,
    ([entered, option]) => {
      if (!entered || !option.remote) return
      ensureFontLoaded(option)
    },
  )

  const activeFontStatus = createMemo<RemoteFontStatus>(() => {
    const option = activeFont()
    if (!option.remote) return 'loaded'
    return fontStatuses()[option.value] ?? getRemoteFontStatus(option.value)
  })

  const isRightLoading = createMemo(
    () => Boolean(activeFont().remote) && activeFontStatus() !== 'loaded' && activeFontStatus() !== 'error',
  )

  const isRightFallback = createMemo(
    () => (Boolean(activeFont().remote) && activeFontStatus() === 'error') || systemFontMissing(),
  )

  const baseSizePx = 14
  const rightSizePx = createMemo(() => {
    if (!matchXHeight()) return baseSizePx
    const ratio = activeFont().xHeightRatio || MAPLE_X_HEIGHT
    return Number((baseSizePx * (MAPLE_X_HEIGHT / ratio)).toFixed(1))
  })

  const activeCode = createMemo(() => {
    if (activeTab() === 'custom') return customCode()
    if (activeTab() === 'markdown' && locale() !== 'en') {
      return PLAYGROUND_LOCALIZED_SAMPLES[locale()] ?? FEATURE_PREVIEW_TABS.find((tab) => tab.id === 'markdown')?.code ?? ''
    }
    return FEATURE_PREVIEW_TABS.find((tab) => tab.id === activeTab())?.code ?? ''
  })

  const stats = createMemo(() => {
    const text = activeCode()
    const lines = text.split('\n')
    const cols = Math.max(16, Math.floor(stageWidthPx() / (baseSizePx * 0.6)))
    const wrappedCount = wordWrap()
      ? lines.reduce((acc, line) => acc + Math.max(0, Math.ceil(line.length / cols) - 1), 0)
      : 0
    return { cols, lines: lines.length, wrapped: wrappedCount }
  })

  const mapleStyle = createMemo<JSX.CSSProperties>(() => ({
    '--ff': MAPLE_FONT_FAMILY,
    'font-size': `${baseSizePx}px`,
    'font-weight': String(weight()),
    'font-variation-settings': `"wght" ${weight()}`,
    'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
    'font-variant-ligatures': ligatures() ? 'contextual' : 'none',
    'white-space': wordWrap() ? 'pre-wrap' : 'pre',
  }))

  const rightStyle = createMemo<JSX.CSSProperties>(() => ({
    '--ff': activeFont().family,
    'font-size': `${rightSizePx()}px`,
    'font-weight': String(weight()),
    'font-feature-settings': ligatures() ? (activeFont().features ?? 'normal') : 'normal',
    'font-variant-ligatures': ligatures() ? 'contextual' : 'none',
    'white-space': wordWrap() ? 'pre-wrap' : 'pre',
  }))

  let leftScrollEl: HTMLDivElement | undefined
  let rightScrollEl: HTMLDivElement | undefined
  let syncingScroll = false

  const syncScroll = (source: 'left' | 'right') => {
    if (syncingScroll || !leftScrollEl || !rightScrollEl) return
    syncingScroll = true
    const from = source === 'left' ? leftScrollEl : rightScrollEl
    const to = source === 'left' ? rightScrollEl : leftScrollEl
    to.scrollTop = from.scrollTop
    to.scrollLeft = from.scrollLeft
    requestAnimationFrame(() => {
      syncingScroll = false
    })
  }

  const innerContent = () => (
      <div class="space-y-8">
        <div class="text-rail-x flex flex-wrap items-end justify-between gap-4 sm:gap-6">
          <Show
            when={props.embedded}
            fallback={
              <SectionHeader
                inset={false}
                eyebrow={t('features.eyebrow')}
                title={t('features.title')}
                dotTone="accent-alt"
              />
            }
          >
            <h3 class="m-0 font-mono text-base font-bold tracking-tight text-ink sm:text-lg">
              <TypewriterText
                text={t('features.title')}
                speed={TYPEWRITER_SPEED.title}
                caret={false}
              />
            </h3>
          </Show>

          <div class="inview-1">
            <a href={buildPlaygroundPath(locale())} class="pill-accent-alt h-9 px-4 text-xs">
              <span>{t('features.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-sm" />
            </a>
          </div>
        </div>

        <SampleCard class="inview-2 w-full">
          <SampleCardHeader>
              {/* Desktop optical alignment: pull select trigger left (1px border + 12px px = 13px) so label aligns with the text rail */}
              <div class="flex min-w-0 flex-1 items-center gap-2 sm:(-ml-[13px] flex-none)">
                <Select
                  size="sm"
                  options={allOptions()}
                  value={activeFont().value}
                  onChange={(nextValue) => {
                    const next = allOptions().find((opt) => opt.value === nextValue)
                    if (!next) return
                    setSelectedFont(next)
                    ensureFontLoaded(next)
                  }}
                  placeholder={t('features.fontPlaceholder')}
                  class="min-w-[140px] flex-1 sm:w-56 sm:flex-none"
                />

                <button
                  type="button"
                  aria-label={t('features.moreOptions')}
                  title={t('features.moreOptions')}
                  aria-expanded={optionsOpen() ? 'true' : 'false'}
                  onClick={() => setOptionsOpen((v) => !v)}
                  class={[
                    'inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-sm border font-mono text-xs transition-colors',
                    optionsOpen() || weight() !== 400 || matchXHeight() || !ligatures() || wordWrap() || activeTab() !== 'markdown'
                      ? 'border-accent/60 bg-accent/7 text-ink'
                      : 'border-border bg-surface text-muted hover:text-ink',
                  ]}
                >
                  <span class="i-lucide-sliders-horizontal text-sm" />
                </button>
              </div>

              <div class="flex w-full items-center justify-end gap-2 sm:w-auto sm:justify-start">
                <SegmentedControl<CompareMode>
                  ariaLabel="Comparison mode"
                  value={mode()}
                  onValueChange={selectMode}
                  layout="auto"
                  class="w-full sm:w-auto"
                  options={[
                    { value: 'side', label: t('features.modeSide') },
                    { value: 'split', label: t('features.modeSplit') },
                    { value: 'toggle', label: t('features.modeToggle') },
                  ]}
                />
              </div>
          </SampleCardHeader>

          <Show when={optionsOpen()}>
            <SampleCardControls class="justify-between gap-x-5 gap-y-3">
              <div class="flex flex-wrap items-center gap-x-5 gap-y-2.5 sm:-ml-[13px]">
                <Select
                  size="sm"
                  class="min-w-0 w-44"
                  value={activeTab()}
                  options={sampleOptions()}
                  onChange={setActiveTab}
                />
                <div class="flex items-center gap-2">
                  <span>{t('specimen.weight')}</span>
                  <Slider
                    min={200}
                    max={700}
                    step={50}
                    value={weight()}
                    onValueChange={setWeight}
                    tone="accent"
                    ariaLabel={t('specimen.weight')}
                    class="w-24"
                  />
                  <span class="w-7 font-semibold tabular-nums text-ink">{weight()}</span>
                </div>
              </div>
              <div class="flex flex-wrap items-center gap-x-5 gap-y-2.5">
                <label class="flex cursor-pointer items-center gap-2">
                  <Switch checked={matchXHeight()} onCheckedChange={setMatchXHeight} ariaLabel={t('features.matchXHeight')} />
                  <span>{t('features.matchXHeight')}</span>
                </label>
                <label class="flex cursor-pointer items-center gap-2">
                  <Switch checked={ligatures()} onCheckedChange={setLigatures} ariaLabel={t('specimen.ligatures')} />
                  <span>{t('specimen.ligatures')}</span>
                </label>
                <label class="flex cursor-pointer items-center gap-2">
                  <Switch checked={wordWrap()} onCheckedChange={setWordWrap} ariaLabel={t('features.wordWrap')} />
                  <span>{t('features.wordWrap')}</span>
                </label>
              </div>
            </SampleCardControls>
          </Show>

          {/* Custom text input panel when Custom tab is selected */}
          <Show when={activeTab() === 'custom'}>
            <div class="card-px border-b border-border bg-surface-elevated/55 py-4">
              <div class="mb-2 flex items-center justify-between gap-2 font-mono text-xs text-subtle">
                <Tooltip>
                  <TooltipTrigger
                    type="button"
                    class="inline-flex cursor-help items-center gap-1.5 text-subtle hover:text-ink"
                  >
                    <span>{t('features.customTab')}</span>
                    <span class="i-lucide-info text-sm" />
                  </TooltipTrigger>
                  <TooltipContent>{t('features.customHint')}</TooltipContent>
                </Tooltip>
                <button
                  type="button"
                  onClick={() => {
                    setCustomCode(DEFAULT_CUSTOM_CODE)
                  }}
                  class="cursor-pointer hover:text-ink"
                >
                  {t('playground.reset')}
                </button>
              </div>
              <textarea
                rows={4}
                value={customCode()}
                onInput={(e) => {
                  setCustomCode(e.currentTarget.value)
                }}
                aria-label={t('features.customHint')}
                class="w-full resize-y rounded-sm border border-border bg-bg p-3 font-mono text-sm leading-relaxed text-ink outline-none focus:border-accent"
              />
            </div>
          </Show>

          {/* Render comparison viewport */}
          <div ref={setStageMeasureEl}>
            <Show when={mode() === 'split'}>
              <SplitCompareStage
                split={split()}
                onSplitChange={setSplit}
                code={activeCode()}
                lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                baseSizePx={baseSizePx}
                rightSizePx={rightSizePx()}
                rightLabel={activeFont().label}
                mapleStyle={mapleStyle()}
                rightStyle={rightStyle()}
                isRightLoading={isRightLoading()}
                isRightFallback={isRightFallback()}
                systemFontMissing={systemFontMissing()}
                fallbackLabel={t('features.fontLoadFallback')}
                missingLabel={t('features.systemMissing')}
              />
            </Show>

            <Show when={mode() === 'side'}>
              <div class="grid h-[420px] grid-cols-1 grid-rows-2 divide-y divide-border sm:h-[460px] md:grid-cols-2 md:grid-rows-1 md:divide-x md:divide-y-0">
                <div class="flex min-h-0 flex-col">
                  <div class="card-px flex h-10 shrink-0 items-center justify-between border-b border-border bg-surface/70 font-mono text-xs">
                    <span class="font-semibold text-accent-ink">Maple Mono</span>
                    <span class="tabular-nums text-subtle">{baseSizePx}px</span>
                  </div>
                  <div
                    ref={leftScrollEl}
                    onScroll={() => syncScroll('left')}
                    class="card-px card-py min-h-0 flex-1 overflow-auto bg-surface"
                  >
                    <CodeHighlight
                      code={activeCode()}
                      lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                      showLineNumbers
                      class="leading-relaxed"
                      style={mapleStyle()}
                    />
                  </div>
                </div>
                <div class="flex min-h-0 flex-col">
                  <div class="card-px flex h-10 shrink-0 items-center justify-between gap-2 border-b border-border bg-surface-elevated/70 font-mono text-xs">
                    <span class="inline-flex min-w-0 items-center gap-1.5 font-semibold text-ink">
                      <Show when={isRightLoading()}>
                        <span class="i-lucide-loader-circle block text-xs shrink-0 animate-spin text-accent-ink" />
                      </Show>
                      <span class="truncate">{activeFont().label}</span>
                    </span>
                    <span class="shrink-0 tabular-nums text-subtle">
                      {rightSizePx()}px
                      <Show when={isRightFallback()}>
                        <span class="text-accent-ink">
                          {` · ${systemFontMissing() ? t('features.systemMissing') : t('features.fontLoadFallback')}`}
                        </span>
                      </Show>
                    </span>
                  </div>
                  <div
                    ref={rightScrollEl}
                    onScroll={() => syncScroll('right')}
                    class="card-px card-py min-h-0 flex-1 overflow-auto bg-surface-elevated/65"
                  >
                    <div class={isRightLoading() ? 'opacity-0' : 'opacity-100 transition-opacity'}>
                      <CodeHighlight
                        code={activeCode()}
                        lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                        showLineNumbers
                        class="leading-relaxed"
                        style={rightStyle()}
                      />
                    </div>
                  </div>
                </div>
              </div>
            </Show>

            <Show when={mode() === 'toggle'}>
              <div class="flex h-[420px] flex-col sm:h-[460px]">
                <div class="card-px flex h-10 shrink-0 items-center justify-between gap-3 border-b border-border bg-surface/70 font-mono text-xs">
                  <span
                    class={[
                      'inline-flex min-w-0 items-center gap-1.5 font-semibold',
                      toggleShowsOther() ? 'text-ink' : 'text-accent-ink',
                    ]}
                  >
                    <Show when={toggleShowsOther() && isRightLoading()}>
                      <span class="i-lucide-loader-circle block text-xs shrink-0 animate-spin text-accent-ink" />
                    </Show>
                    <span class="truncate">
                      {toggleShowsOther()
                        ? `${activeFont().label} · ${rightSizePx()}px`
                        : `Maple Mono · ${baseSizePx}px`}
                    </span>
                    <Show when={toggleShowsOther() && isRightFallback()}>
                      <span class="shrink-0 text-xs text-accent-ink">
                        · {systemFontMissing() ? t('features.systemMissing') : t('features.fontLoadFallback')}
                      </span>
                    </Show>
                  </span>
                  <button
                    type="button"
                    onClick={() => setToggleShowsOther((v) => !v)}
                    class="inline-flex h-6.5 shrink-0 cursor-pointer items-center gap-1.5 rounded-full border border-border-strong bg-bg/80 px-3 font-mono text-xs font-medium text-ink transition-colors hover:(border-ink/30 bg-surface)"
                  >
                    <span class="i-lucide-arrow-left-right text-xs" />
                    <span>{t('features.flipBtn')}</span>
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => setToggleShowsOther((v) => !v)}
                  class={[
                    'card-px card-py flex min-h-0 w-full flex-1 flex-col items-stretch justify-start overflow-auto text-left transition-colors',
                    toggleShowsOther() ? 'bg-surface-elevated/65' : 'bg-surface',
                  ]}
                >
                  <div
                    class={[
                      'w-full',
                      toggleShowsOther() && isRightLoading()
                        ? 'opacity-0'
                        : 'opacity-100 transition-opacity',
                    ]}
                  >
                    <CodeHighlight
                      code={activeCode()}
                      lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                      showLineNumbers
                      class="leading-relaxed"
                      style={toggleShowsOther() ? rightStyle() : mapleStyle()}
                    />
                  </div>
                </button>
              </div>
            </Show>
          </div>

          {/* Dynamic layout statistics footer */}
          <div class="card-px flex flex-wrap items-center justify-between gap-3 border-t border-border bg-surface-elevated/65 py-2.5 font-mono text-xs tabular-nums text-subtle">
            <span>
              ~{stats().cols} {t('features.statsCols')} · {stats().lines} {t('features.statsLines')}
              <Show when={wordWrap() && stats().wrapped > 0}>
                {` · ${stats().wrapped} ${t('features.statsWrapped')}`}
              </Show>
            </span>
            <Show when={matchXHeight()}>
              <span class="text-ink">
                Maple Mono {baseSizePx.toFixed(1)}px · {activeFont().label} {rightSizePx().toFixed(1)}px
              </span>
            </Show>
          </div>

        </SampleCard>
      </div>
  )

  return (
    <Show
      when={props.embedded}
      fallback={
        <section ref={sectionRef} id="compare" class="editorial-section">
          <div class="section-shell">{innerContent()}</div>
        </section>
      }
    >
      <div ref={(el) => (sectionRef = el)} id="compare" class="scroll-mt-[calc(var(--header-height)+1.5rem)]">
        {innerContent()}
      </div>
    </Show>
  )
}
