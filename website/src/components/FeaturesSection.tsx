import type { JSX } from '@solidjs/web'
import { Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import { FEATURE_PREVIEW_TABS } from '../data/samples'
import { buildPlaygroundPath, useI18n } from '../i18n'
import { isLocalFontAvailable } from '../lib/glyph-coverage'
import {
  type RemoteFontSpec,
  type RemoteFontStatus,
  getRemoteFontStatus,
  loadRemoteFont,
} from '../lib/remote-fonts'
import { CodeHighlight } from './CodeHighlight'
import { Combobox, SectionHeader, SegmentedControl, Select, Slider, Switch } from './ui'

type CompareMode = 'split' | 'side' | 'toggle'

interface FontCompareOption {
  value: string
  label: string
  family: string
  features?: string
  /** Approximate x-height / em ratio for optional Match x-height comparison. */
  xHeightRatio: number
  /** Local system font family name probed via canvas metric fingerprinting. */
  probeName?: string
  remote?: RemoteFontSpec
  isLocalUpload?: boolean
}

const MAPLE_FONT_FAMILY =
  '"Maple Mono VF", "Maple Mono CJK CN", "Maple Mono CJK TC", "Maple Mono CJK JP", "Maple Mono CJK KR", "Maple Mono CJK Subset", monospace'
const MAPLE_X_HEIGHT = 0.55

const DEFAULT_CUSTOM_CODE = `// Paste or type your own code to compare fairly
export const compare = (a: string, b: string) => {
  return a !== b ? \`\${a} => \${b}\` : "identical (0xA12)";
};`

function fontsourceSpec(
  id: string,
  familyName: string,
  pkg: string,
  variant: 'italic' | 'medium',
): RemoteFontSpec {
  const base = `https://cdn.jsdelivr.net/npm/@fontsource/${pkg}@latest`
  if (variant === 'italic') {
    return {
      id,
      familyName,
      stylesheets: [`${base}/400.css`, `${base}/400-italic.css`],
      descriptors: [`400 14px "${familyName}"`, `italic 400 14px "${familyName}"`],
    }
  }
  return {
    id,
    familyName,
    stylesheets: [`${base}/400.css`, `${base}/500.css`],
    descriptors: [`400 14px "${familyName}"`, `500 14px "${familyName}"`],
  }
}

const DEFAULT_COMPARE_OPTION: FontCompareOption = {
  value: 'jetbrains',
  label: 'JetBrains Mono',
  family: '"JetBrains Mono", ui-monospace, monospace',
  features: '"calt" 1',
  xHeightRatio: 0.55,
  remote: fontsourceSpec('jetbrains', 'JetBrains Mono', 'jetbrains-mono', 'italic'),
}

const BUILTIN_COMPARE_OPTIONS: readonly FontCompareOption[] = [
  DEFAULT_COMPARE_OPTION,
  {
    value: 'fira',
    label: 'Fira Code',
    family: '"Fira Code", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.53,
    remote: fontsourceSpec('fira', 'Fira Code', 'fira-code', 'medium'),
  },
  {
    value: 'cascadia',
    label: 'Cascadia Code',
    family: '"Cascadia Code", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.53,
    remote: fontsourceSpec('cascadia', 'Cascadia Code', 'cascadia-code', 'italic'),
  },
  {
    value: 'geist',
    label: 'Geist Mono',
    family: '"Geist Mono", ui-monospace, monospace',
    xHeightRatio: 0.54,
    remote: fontsourceSpec('geist', 'Geist Mono', 'geist-mono', 'medium'),
  },
  {
    value: 'commit',
    label: 'Commit Mono',
    family: '"Commit Mono", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.52,
    remote: fontsourceSpec('commit', 'Commit Mono', 'commit-mono', 'italic'),
  },
  {
    value: 'monaspace',
    label: 'Monaspace Neon',
    family: '"Monaspace Neon", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.53,
    remote: fontsourceSpec('monaspace', 'Monaspace Neon', 'monaspace-neon', 'italic'),
  },
  {
    value: 'iosevka',
    label: 'Iosevka',
    family: '"Iosevka", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.52,
    remote: fontsourceSpec('iosevka', 'Iosevka', 'iosevka', 'italic'),
  },
  {
    value: 'victor',
    label: 'Victor Mono',
    family: '"Victor Mono", ui-monospace, monospace',
    features: '"calt" 1',
    xHeightRatio: 0.52,
    remote: fontsourceSpec('victor', 'Victor Mono', 'victor-mono', 'italic'),
  },
  {
    value: 'hack',
    label: 'Hack',
    family: '"Hack", ui-monospace, monospace',
    xHeightRatio: 0.547,
    remote: {
      id: 'hack',
      familyName: 'Hack',
      stylesheets: ['https://cdn.jsdelivr.net/npm/hack-font@3/build/web/hack.css'],
      descriptors: ['400 14px "Hack"', 'italic 400 14px "Hack"'],
    },
  },
  {
    value: 'source-code',
    label: 'Source Code Pro',
    family: '"Source Code Pro", ui-monospace, monospace',
    xHeightRatio: 0.486,
    remote: fontsourceSpec('source-code', 'Source Code Pro', 'source-code-pro', 'italic'),
  },
  {
    value: 'ibm-plex',
    label: 'IBM Plex Mono',
    family: '"IBM Plex Mono", ui-monospace, monospace',
    xHeightRatio: 0.516,
    remote: fontsourceSpec('ibm-plex', 'IBM Plex Mono', 'ibm-plex-mono', 'italic'),
  },
  {
    value: 'ubuntu',
    label: 'Ubuntu Mono',
    family: '"Ubuntu Mono", ui-monospace, monospace',
    xHeightRatio: 0.51,
    remote: fontsourceSpec('ubuntu', 'Ubuntu Mono', 'ubuntu-mono', 'italic'),
  },
  {
    value: 'sf-mono',
    label: 'SF Mono / Menlo',
    family: '"SF Mono", Menlo, ui-monospace, monospace',
    xHeightRatio: 0.547,
    probeName: 'SF Mono',
  },
  {
    value: 'consolas',
    label: 'Consolas',
    family: 'Consolas, ui-monospace, monospace',
    xHeightRatio: 0.494,
    probeName: 'Consolas',
  },
  {
    value: 'courier',
    label: 'Courier New',
    family: '"Courier New", ui-monospace, monospace',
    xHeightRatio: 0.423,
    probeName: 'Courier New',
  },
]

interface SplitCompareStageProps {
  split: number
  onSplitChange: (next: number) => void
  code: string
  lang: 'code' | 'markdown'
  baseSizePx: number
  rightSizePx: number
  rightLabel: string
  mapleStyle: JSX.CSSProperties
  rightStyle: JSX.CSSProperties
  isRightLoading: boolean
  isRightFallback: boolean
  systemFontMissing: boolean
  fallbackLabel: string
  missingLabel: string
}

function SplitCompareStage(props: SplitCompareStageProps): JSX.Element {
  const [dragging, setDragging] = createSignal(false)
  let stageRef: HTMLDivElement | undefined

  const updateSplitFromClientX = (stage: HTMLElement, clientX: number) => {
    const rect = stage.getBoundingClientRect()
    if (rect.width <= 0) return
    const next = ((clientX - rect.left) / rect.width) * 100
    props.onSplitChange(Math.max(4, Math.min(96, next)))
  }

  const onPointerDown = (ev: PointerEvent) => {
    if (!stageRef) return
    setDragging(true)
    stageRef.setPointerCapture(ev.pointerId)
    updateSplitFromClientX(stageRef, ev.clientX)
  }

  const onPointerMove = (ev: PointerEvent) => {
    if (!dragging() || !stageRef) return
    updateSplitFromClientX(stageRef, ev.clientX)
  }

  const onPointerUp = (ev: PointerEvent) => {
    if (!stageRef) return
    if (stageRef.hasPointerCapture(ev.pointerId)) {
      stageRef.releasePointerCapture(ev.pointerId)
    }
    setDragging(false)
  }

  const onKeyDown = (ev: KeyboardEvent) => {
    const step = ev.shiftKey ? 10 : 2
    if (ev.key === 'ArrowLeft') {
      ev.preventDefault()
      props.onSplitChange(Math.max(4, props.split - step))
    } else if (ev.key === 'ArrowRight') {
      ev.preventDefault()
      props.onSplitChange(Math.min(96, props.split + step))
    }
  }

  return (
    <div class="flex h-[420px] flex-col sm:h-[460px]">
      <div class="flex h-10 shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)]/70 px-5 font-mono text-[11px]">
        <span class="truncate font-semibold text-[var(--accent)]">
          Maple Mono · {props.baseSizePx}px
        </span>
        <span class="inline-flex shrink-0 items-center gap-1.5 font-medium text-[var(--muted)]">
          <Show when={props.isRightLoading}>
            <span class="i-lucide-loader-circle block size-3 animate-spin text-[var(--accent)]" />
          </Show>
          <span>{props.rightLabel} · {props.rightSizePx}px</span>
          <Show when={props.isRightFallback}>
            <span class="text-[10px] text-[var(--accent)]">
              · {props.systemFontMissing ? props.missingLabel : props.fallbackLabel}
            </span>
          </Show>
        </span>
      </div>

      <div
        ref={stageRef}
        class="relative min-h-0 flex-1 cursor-ew-resize overflow-hidden select-none"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <div class="absolute inset-0 overflow-hidden bg-[var(--surface-elevated)]/65 p-5 sm:p-6">
          <div class={props.isRightLoading ? 'opacity-0' : 'opacity-100 transition-opacity'}>
            <CodeHighlight
              code={props.code}
              lang={props.lang}
              showLineNumbers
              class="leading-[1.82]"
              style={props.rightStyle}
            />
          </div>
        </div>

        <div
          class="pointer-events-none absolute inset-0 overflow-hidden bg-[var(--surface)] p-5 sm:p-6"
          style={{ 'clip-path': `inset(0 ${100 - props.split}% 0 0)` }}
        >
          <CodeHighlight
            code={props.code}
            lang={props.lang}
            showLineNumbers
            class="leading-[1.82]"
            style={props.mapleStyle}
          />
        </div>

        <div
          role="slider"
          tabindex={0}
          aria-label={`Compare Maple Mono and ${props.rightLabel}`}
          aria-valuemin={4}
          aria-valuemax={96}
          aria-valuenow={Math.round(props.split)}
          onKeyDown={onKeyDown}
          class="absolute inset-y-0 z-20 flex w-0.5 -translate-x-1/2 items-center justify-center bg-[var(--accent)] outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
          style={{ left: `${props.split}%` }}
        >
          <div class="flex size-9 items-center justify-center rounded-full border border-[var(--accent)] bg-[var(--surface-elevated)] text-[var(--accent)] shadow-[0_4px_14px_rgba(0,0,0,0.18)]">
            <span class="i-lucide-move-horizontal block size-4" />
          </div>
        </div>
      </div>
    </div>
  )
}

export function FeaturesSection(): JSX.Element {
  const { locale, t } = useI18n()
  let sectionRef: HTMLElement | undefined
  let localFontInputRef: HTMLInputElement | undefined
  const [stageMeasureEl, setStageMeasureEl] = createSignal<HTMLDivElement | undefined>()

  const [selectedFont, setSelectedFont] = createSignal<FontCompareOption>(DEFAULT_COMPARE_OPTION)
  const [localFonts, setLocalFonts] = createSignal<FontCompareOption[]>([])
  const [localFontError, setLocalFontError] = createSignal<string | null>(null)
  const [activeTab, setActiveTab] = createSignal('markdown')
  const sampleOptions = createMemo(() => [
    { value: 'custom', label: t('features.customTab') },
    ...FEATURE_PREVIEW_TABS.map(({ id, label }) => ({ value: id, label })),
  ])
  const [customCode, setCustomCode] = createSignal(DEFAULT_CUSTOM_CODE)
  const [mode, setMode] = createSignal<CompareMode>('split')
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
    [...localFonts(), ...BUILTIN_COMPARE_OPTIONS].map((opt) => ({
      ...opt,
      style: { 'font-family': opt.family } satisfies JSX.CSSProperties,
    })),
  )
  const activeFont = createMemo(() => {
    const current = selectedFont() ?? DEFAULT_COMPARE_OPTION
    return allOptions().find((opt) => opt.value === current.value) ?? {
      ...current,
      style: { 'font-family': current.family } satisfies JSX.CSSProperties,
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

  const handleLocalFontUpload = async (file: File | undefined) => {
    if (!file || typeof window === 'undefined' || typeof FontFace === 'undefined') return
    setLocalFontError(null)
    try {
      const buffer = await file.arrayBuffer()
      const cleanName = file.name.replace(/\.(ttf|otf|woff2)$/i, '').replace(/["'\\]/g, '') || 'Local Font'
      const uniqueFamily = `MapleCompareLocal-${Date.now()}`
      const face = new FontFace(uniqueFamily, buffer)
      await face.load()
      document.fonts.add(face)
      const opt: FontCompareOption = {
        value: `local-${uniqueFamily}`,
        label: `${cleanName} (Local)`,
        family: `"${uniqueFamily}", ui-monospace, monospace`,
        features: '"calt" 1',
        xHeightRatio: MAPLE_X_HEIGHT,
        isLocalUpload: true,
      }
      setLocalFonts((prev) => [opt, ...prev.slice(0, 3)])
      setSelectedFont(opt)
    } catch {
      setLocalFontError(t('features.localFontError'))
    }
  }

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
    'font-family': MAPLE_FONT_FAMILY,
    'font-size': `${baseSizePx}px`,
    'font-weight': String(weight()),
    'font-variation-settings': `"wght" ${weight()}`,
    'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
    'font-variant-ligatures': ligatures() ? 'contextual' : 'none',
    'white-space': wordWrap() ? 'pre-wrap' : 'pre',
  }))

  const rightStyle = createMemo<JSX.CSSProperties>(() => ({
    'font-family': activeFont().family,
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

  return (
    <section ref={sectionRef} id="compare" class="editorial-section">
      <div class="section-shell space-y-8">
        <div class="flex flex-wrap items-end justify-between gap-6">
          <SectionHeader
            eyebrow={t('features.eyebrow')}
            title={t('features.title')}
            copy={t('features.copy')}
            class="max-w-[58ch]"
            copyClass="max-w-[56ch]"
          />

          <a href={buildPlaygroundPath(locale())} class="inview-1 pill-secondary h-9 px-4 text-[12px]">
            <span>{t('features.openPlayground')}</span>
            <span class="i-lucide-arrow-right text-[13px]" />
          </a>
        </div>

        <div class="inview-2 specimen-card w-full overflow-hidden">
          <div class="border-b border-[var(--border)] bg-[var(--surface-elevated)]/80">
            <div class="flex flex-wrap items-center justify-between gap-3 p-4 sm:px-5">
              <div class="flex min-w-0 flex-1 flex-wrap items-center gap-2 sm:flex-none">
                <Combobox
                  items={allOptions()}
                  value={activeFont()}
                  onValueChange={(next) => {
                    setSelectedFont(next)
                    ensureFontLoaded(next)
                  }}
                  placeholder={t('features.fontPlaceholder')}
                  emptyText={t('features.fontSearchEmpty')}
                  class="flex-1 sm:w-56 sm:flex-none"
                  popupClass="min-w-60"
                />

              <button
                type="button"
                onClick={() => localFontInputRef?.click()}
                title={t('features.localFontHint')}
                class="inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-sm px-2 font-mono text-[12px] text-[var(--muted)] transition-colors hover:(bg-[var(--surface)] text-[var(--ink)])"
              >
                <span class="i-lucide-upload text-[13px]" />
                <span>{t('features.localFontBtn')}</span>
              </button>
              <input
                ref={localFontInputRef}
                type="file"
                accept=".ttf,.otf,.woff2"
                class="hidden"
                onChange={(e) => {
                  void handleLocalFontUpload(e.currentTarget.files?.[0])
                  e.currentTarget.value = ''
                }}
              />
              </div>

              <div class="flex flex-wrap items-center gap-3">
                <SegmentedControl<CompareMode>
                  ariaLabel="Comparison mode"
                  value={mode()}
                  onValueChange={setMode}
                  options={[
                    { value: 'split', label: t('features.modeSplit') },
                    { value: 'side', label: t('features.modeSide') },
                    { value: 'toggle', label: t('features.modeToggle') },
                  ]}
                />

                <button
                  type="button"
                  aria-expanded={optionsOpen() ? 'true' : 'false'}
                  onClick={() => setOptionsOpen((v) => !v)}
                  class={[
                    'inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-sm border px-2.5 font-mono text-[11.5px] transition-colors',
                    optionsOpen() || weight() !== 400 || matchXHeight() || !ligatures() || wordWrap() || activeTab() !== 'markdown'
                      ? 'border-[var(--accent)]/60 bg-[var(--accent-soft)]/50 text-[var(--ink)]'
                      : 'border-[var(--border)] bg-[var(--surface)] text-[var(--muted)] hover:text-[var(--ink)]',
                  ]}
                >
                  <span class="i-lucide-sliders-horizontal text-[12.5px]" />
                  <span>{t('features.moreOptions')}</span>
                </button>
              </div>
            </div>

            <Show when={optionsOpen()}>
              <div class="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 border-t border-[var(--border)] bg-[var(--surface)]/65 px-4 py-3 font-mono text-[12px] text-[var(--muted)] sm:px-5">
                <div class="flex flex-wrap items-center gap-x-5 gap-y-2.5">
                  <Select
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
                      ariaLabel={t('specimen.weight')}
                      class="w-24"
                    />
                    <span class="w-7 font-semibold tabular-nums text-[var(--ink)]">{weight()}</span>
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
              </div>
            </Show>
          </div>

          <Show when={localFontError()}>
            {(msg) => (
              <div class="border-b border-red-500/30 bg-red-500/10 px-5 py-2 font-mono text-[11.5px] text-red-600 dark:text-red-400">
                {msg()}
              </div>
            )}
          </Show>

          {/* Custom text input panel when Custom tab is selected */}
          <Show when={activeTab() === 'custom'}>
            <div class="border-b border-[var(--border)] bg-[var(--surface-elevated)]/55 p-4 sm:px-6">
              <div class="mb-2 flex items-center justify-between gap-2 font-mono text-[11px] text-[var(--subtle)]">
                <span>{t('features.customHint')}</span>
                <button
                  type="button"
                  onClick={() => {
                    setCustomCode(DEFAULT_CUSTOM_CODE)
                  }}
                  class="cursor-pointer hover:text-[var(--ink)]"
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
                class="w-full resize-y rounded-sm border border-[var(--border)] bg-[var(--bg)] p-3 font-mono text-[13px] leading-[1.6] text-[var(--ink)] outline-none focus:border-[var(--accent)]"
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
              <div class="grid h-[420px] grid-cols-1 grid-rows-2 divide-y divide-[var(--border)] sm:h-[460px] md:grid-cols-2 md:grid-rows-1 md:divide-x md:divide-y-0">
                <div class="flex min-h-0 flex-col">
                  <div class="flex h-10 shrink-0 items-center justify-between border-b border-[var(--border)] bg-[var(--surface)]/70 px-5 font-mono text-[11px]">
                    <span class="font-semibold text-[var(--accent)]">Maple Mono</span>
                    <span class="tabular-nums text-[var(--subtle)]">{baseSizePx}px</span>
                  </div>
                  <div
                    ref={leftScrollEl}
                    onScroll={() => syncScroll('left')}
                    class="min-h-0 flex-1 overflow-auto bg-[var(--surface)] p-5 sm:p-6"
                  >
                    <CodeHighlight
                      code={activeCode()}
                      lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                      showLineNumbers
                      class="leading-[1.82]"
                      style={mapleStyle()}
                    />
                  </div>
                </div>
                <div class="flex min-h-0 flex-col">
                  <div class="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-elevated)]/70 px-5 font-mono text-[11px]">
                    <span class="inline-flex min-w-0 items-center gap-1.5 font-semibold text-[var(--ink)]">
                      <Show when={isRightLoading()}>
                        <span class="i-lucide-loader-circle block size-3 shrink-0 animate-spin text-[var(--accent)]" />
                      </Show>
                      <span class="truncate">{activeFont().label}</span>
                    </span>
                    <span class="shrink-0 tabular-nums text-[var(--subtle)]">
                      {rightSizePx()}px
                      <Show when={isRightFallback()}>
                        <span class="text-[var(--accent)]">
                          {` · ${systemFontMissing() ? t('features.systemMissing') : t('features.fontLoadFallback')}`}
                        </span>
                      </Show>
                    </span>
                  </div>
                  <div
                    ref={rightScrollEl}
                    onScroll={() => syncScroll('right')}
                    class="min-h-0 flex-1 overflow-auto bg-[var(--surface-elevated)]/65 p-5 sm:p-6"
                  >
                    <div class={isRightLoading() ? 'opacity-0' : 'opacity-100 transition-opacity'}>
                      <CodeHighlight
                        code={activeCode()}
                        lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                        showLineNumbers
                        class="leading-[1.82]"
                        style={rightStyle()}
                      />
                    </div>
                  </div>
                </div>
              </div>
            </Show>

            <Show when={mode() === 'toggle'}>
              <div class="flex h-[420px] flex-col sm:h-[460px]">
                <div class="flex h-10 shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)]/70 px-5 font-mono text-[11px]">
                  <span
                    class={[
                      'inline-flex min-w-0 items-center gap-1.5 font-semibold',
                      toggleShowsOther() ? 'text-[var(--ink)]' : 'text-[var(--accent)]',
                    ]}
                  >
                    <Show when={toggleShowsOther() && isRightLoading()}>
                      <span class="i-lucide-loader-circle block size-3 shrink-0 animate-spin text-[var(--accent)]" />
                    </Show>
                    <span class="truncate">
                      {toggleShowsOther()
                        ? `${activeFont().label} · ${rightSizePx()}px`
                        : `Maple Mono · ${baseSizePx}px`}
                    </span>
                    <Show when={toggleShowsOther() && isRightFallback()}>
                      <span class="shrink-0 text-[10px] text-[var(--accent)]">
                        · {systemFontMissing() ? t('features.systemMissing') : t('features.fontLoadFallback')}
                      </span>
                    </Show>
                  </span>
                  <button
                    type="button"
                    onClick={() => setToggleShowsOther((v) => !v)}
                    class="inline-flex h-6.5 shrink-0 cursor-pointer items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/80 px-3 font-mono text-[11px] font-medium text-[var(--ink)] transition-colors hover:(border-[var(--ink)]/30 bg-[var(--surface)])"
                  >
                    <span class="i-lucide-arrow-left-right text-[12px]" />
                    <span>{t('features.flipBtn')}</span>
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => setToggleShowsOther((v) => !v)}
                  class={[
                    'flex min-h-0 w-full flex-1 flex-col items-stretch justify-start overflow-auto p-5 text-left transition-colors sm:p-6',
                    toggleShowsOther() ? 'bg-[var(--surface-elevated)]/65' : 'bg-[var(--surface)]',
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
                      class="leading-[1.82]"
                      style={toggleShowsOther() ? rightStyle() : mapleStyle()}
                    />
                  </div>
                </button>
              </div>
            </Show>
          </div>

          {/* Dynamic layout statistics footer */}
          <div class="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] bg-[var(--surface-elevated)]/65 px-5 py-2.5 font-mono text-[11px] tabular-nums text-[var(--subtle)]">
            <span>
              ~{stats().cols} {t('features.statsCols')} · {stats().lines} {t('features.statsLines')}
              <Show when={wordWrap() && stats().wrapped > 0}>
                {` · ${stats().wrapped} ${t('features.statsWrapped')}`}
              </Show>
            </span>
            <Show when={matchXHeight()}>
              <span class="text-[var(--ink)]">
                Maple Mono {baseSizePx.toFixed(1)}px · {activeFont().label} {rightSizePx().toFixed(1)}px
              </span>
            </Show>
          </div>

        </div>
      </div>
    </section>
  )
}
