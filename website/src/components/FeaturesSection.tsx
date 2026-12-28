import { Combobox } from 'brace-ui/combobox'
import type { JSX } from '@solidjs/web'
import { Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import { FEATURE_PREVIEW_TABS } from '../data/samples'
import { buildPlaygroundPath, useI18n } from '../i18n'
import { loadCustomTextDraft, saveCustomTextDraft } from '../lib/font-config'
import { isLocalFontAvailable } from '../lib/glyph-coverage'
import {
  type RemoteFontSpec,
  type RemoteFontStatus,
  getRemoteFontStatus,
  loadRemoteFont,
} from '../lib/remote-fonts'
import { CodeHighlight } from './CodeHighlight'
import { SectionHeader, SegmentedControl, Select, Slider, Switch } from './ui'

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

const MAPLE_FONT_FAMILY = '"Maple Mono VF", "Maple Mono CJK Subset", monospace'
const MAPLE_X_HEIGHT = 0.55

const DEFAULT_CUSTOM_CODE = `// Paste or type your own code to compare fairly
export const compare = (a: string, b: string) => {
  return a !== b ? \`\${a} => \${b}\` : "identical (0xA12)";
};`

function handlePopupWheel(ev: WheelEvent): void {
  const popup = ev.currentTarget
  if (!(popup instanceof HTMLElement)) {
    return
  }
  const target = ev.target instanceof Element ? ev.target : null
  const list = target?.closest('[role="listbox"]')
  if (!(list instanceof HTMLElement) || !popup.contains(list)) {
    ev.preventDefault()
    return
  }
  if (list.scrollHeight <= list.clientHeight) {
    ev.preventDefault()
    return
  }
  const dy = ev.deltaY * (ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? list.clientHeight : 1)
  if (dy === 0 || ev.ctrlKey) {
    return
  }
  const maxScroll = list.scrollHeight - list.clientHeight
  if (dy > 0 && list.scrollTop + dy >= maxScroll) {
    list.scrollTop = maxScroll
    ev.preventDefault()
  } else if (dy < 0 && list.scrollTop + dy <= 0) {
    list.scrollTop = 0
    ev.preventDefault()
  }
}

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
  const [dragging, setDragging] = createSignal(false)
  const [sectionEntered, setSectionEntered] = createSignal(false)
  const [fontStatuses, setFontStatuses] = createSignal<Record<string, RemoteFontStatus>>({})
  const [popupEl, setPopupEl] = createSignal<HTMLDivElement | null>(null)
  const [matchXHeight, setMatchXHeight] = createSignal(false)
  const [ligatures, setLigatures] = createSignal(true)
  const [wordWrap, setWordWrap] = createSignal(false)
  const [weight, setWeight] = createSignal(400)
  const [stageWidthPx, setStageWidthPx] = createSignal(720)
  const [systemFontMissing, setSystemFontMissing] = createSignal(false)
  const [optionsOpen, setOptionsOpen] = createSignal(false)

  const allOptions = createMemo(() => [...localFonts(), ...BUILTIN_COMPARE_OPTIONS])
  const activeFont = createMemo(() => selectedFont() ?? DEFAULT_COMPARE_OPTION)

  // Hydrate shared custom draft if present.
  onSettled(() => {
    const draft = loadCustomTextDraft()
    if (draft && draft.trim().length > 0) {
      setCustomCode(draft)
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

  createEffect(
    () => popupEl(),
    (el) => {
      if (!el) return
      el.addEventListener('wheel', handlePopupWheel, { passive: false })
      return () => el.removeEventListener('wheel', handlePopupWheel)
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

  const updateSplitFromClientX = (stage: HTMLElement, clientX: number) => {
    const rect = stage.getBoundingClientRect()
    if (rect.width <= 0) return
    const next = ((clientX - rect.left) / rect.width) * 100
    setSplit(Math.max(4, Math.min(96, next)))
  }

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
    <section ref={sectionRef} id="compare" class="editorial-rule py-24 sm:py-28">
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
                <Combobox.Root<FontCompareOption>
                items={allOptions()}
                value={activeFont()}
                preventScroll
                onValueChange={(next) => {
                  if (next) {
                    setSelectedFont(next)
                    ensureFontLoaded(next)
                  }
                }}
                itemToStringLabel={(item) => item.label}
                itemToStringValue={(item) => item.value}
                isItemEqualToValue={(a, b) => a.value === b.value}
              >
                <Combobox.InputGroup class="relative flex h-9 min-w-0 flex-1 items-center rounded-sm border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-3 transition-colors focus-within:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)]) sm:w-56 sm:flex-none">
                  <Combobox.Input
                    placeholder={t('features.fontPlaceholder')}
                    aria-label={t('features.fontPlaceholder')}
                    class="w-full min-w-0 bg-transparent pr-2 font-mono text-[12px] text-[var(--ink)] outline-none placeholder:text-[var(--subtle)]"
                  />
                  <Combobox.Trigger
                    aria-label={t('features.fontPlaceholder')}
                    class="flex shrink-0 cursor-pointer items-center text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
                  >
                    <Combobox.Icon class="transition-transform duration-150 data-[popup-open]:rotate-180">
                      <span class="i-lucide-chevrons-up-down block size-3.5" />
                    </Combobox.Icon>
                  </Combobox.Trigger>
                </Combobox.InputGroup>
                <Combobox.Portal>
                  <Combobox.Positioner side="bottom" sideOffset={6} align="end" class="z-50 outline-none">
                    <Combobox.Popup
                      ref={(el) => setPopupEl(el)}
                      class="min-w-60 origin-top overscroll-contain data-[side=top]:origin-bottom rounded-md border border-[var(--border-strong)] bg-[var(--surface-elevated)] p-1 text-[var(--ink)] shadow-[0_10px_28px_rgba(0,0,0,0.22)] [transition-property:opacity,transform] duration-160 ease-out data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5"
                    >
                      <Combobox.Empty class="px-3 py-2 font-mono text-[12px] text-[var(--subtle)] empty:hidden">
                        {t('features.fontSearchEmpty')}
                      </Combobox.Empty>
                      <Combobox.List class="max-h-72 overflow-y-auto overscroll-contain outline-none">
                        {(item: FontCompareOption) => (
                          <Combobox.Item
                            value={item}
                            class="flex cursor-pointer items-center justify-between gap-3 rounded-sm px-2.5 py-1.5 font-mono text-[12px] text-[var(--muted)] outline-none select-none data-[highlighted]:(bg-[var(--surface)] text-[var(--ink)]) data-[selected]:(font-medium text-[var(--ink)])"
                          >
                            <span class="min-w-0 truncate" style={{ 'font-family': item.family }}>
                              {item.label}
                            </span>
                            <span class="flex size-3.5 shrink-0 items-center justify-center">
                              <Combobox.ItemIndicator class="flex items-center justify-center text-[var(--accent)]">
                                <span class="i-lucide-check block size-3.5" />
                              </Combobox.ItemIndicator>
                            </span>
                          </Combobox.Item>
                        )}
                      </Combobox.List>
                    </Combobox.Popup>
                  </Combobox.Positioner>
                </Combobox.Portal>
              </Combobox.Root>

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

                <div class="flex items-center gap-2 font-mono text-[12px] text-[var(--muted)]">
                  <span>{t('specimen.weight')}</span>
                  <Slider
                    min={200}
                    max={700}
                    step={50}
                    value={weight()}
                    onValueChange={setWeight}
                    ariaLabel={t('specimen.weight')}
                    class="w-20"
                  />
                  <span class="w-7 tabular-nums text-[var(--ink)]">{weight()}</span>
                </div>

                <button
                  type="button"
                  aria-expanded={optionsOpen() ? 'true' : 'false'}
                  onClick={() => setOptionsOpen((v) => !v)}
                  class={[
                    'inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-sm border px-2.5 font-mono text-[11.5px] transition-colors',
                    optionsOpen() || matchXHeight() || !ligatures() || wordWrap() || activeTab() !== 'markdown'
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
                <Select
                  class="min-w-0 w-44"
                  value={activeTab()}
                  options={sampleOptions()}
                  onChange={setActiveTab}
                />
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
                    saveCustomTextDraft(DEFAULT_CUSTOM_CODE)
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
                  const val = e.currentTarget.value
                  setCustomCode(val)
                  saveCustomTextDraft(val)
                }}
                aria-label={t('features.customHint')}
                class="w-full resize-y rounded-sm border border-[var(--border)] bg-[var(--bg)] p-3 font-mono text-[13px] leading-[1.6] text-[var(--ink)] outline-none focus:border-[var(--accent)]"
              />
            </div>
          </Show>

          {/* Render comparison viewport */}
          <div ref={setStageMeasureEl}>
            <Show when={mode() === 'split'}>
              {(() => {
                let stageRef: HTMLDivElement | undefined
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
                    setSplit((prev) => Math.max(4, prev - step))
                  } else if (ev.key === 'ArrowRight') {
                    ev.preventDefault()
                    setSplit((prev) => Math.min(96, prev + step))
                  }
                }
                return (
                  <div
                    ref={stageRef}
                    class="relative h-[400px] cursor-ew-resize overflow-hidden select-none sm:h-[440px]"
                    onPointerDown={onPointerDown}
                    onPointerMove={onPointerMove}
                    onPointerUp={onPointerUp}
                    onPointerCancel={onPointerUp}
                  >
                    <div class="absolute inset-0 overflow-hidden bg-[var(--surface-elevated)]/65 p-6 sm:p-8">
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

                    <div
                      class="pointer-events-none absolute inset-0 overflow-hidden bg-[var(--surface)] p-6 sm:p-8"
                      style={{ 'clip-path': `inset(0 ${100 - split()}% 0 0)` }}
                    >
                      <CodeHighlight
                        code={activeCode()}
                        lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                        showLineNumbers
                        class="leading-[1.82]"
                        style={mapleStyle()}
                      />
                    </div>

                    <span
                      aria-hidden="true"
                      class="pointer-events-none absolute bottom-4 left-4 z-10 rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/88 px-3 py-1 font-mono text-[11px] font-semibold text-[var(--accent)]"
                    >
                      Maple Mono · {baseSizePx}px
                    </span>
                    <span
                      aria-hidden="true"
                      class="pointer-events-none absolute right-4 bottom-4 z-10 inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/88 px-3 py-1 font-mono text-[11px] font-medium text-[var(--muted)]"
                    >
                      <Show when={isRightLoading()}>
                        <span class="i-lucide-loader-circle block size-3 animate-spin text-[var(--accent)]" />
                      </Show>
                      <span>{activeFont().label} · {rightSizePx()}px</span>
                      <Show when={isRightFallback()}>
                        <span class="text-[10px] text-[var(--accent)]">
                          · {systemFontMissing() ? t('features.systemMissing') : t('features.fontLoadFallback')}
                        </span>
                      </Show>
                    </span>

                    <div
                      role="slider"
                      tabindex={0}
                      aria-label={`Compare Maple Mono and ${activeFont().label}`}
                      aria-valuemin={4}
                      aria-valuemax={96}
                      aria-valuenow={Math.round(split())}
                      onKeyDown={onKeyDown}
                      class="absolute inset-y-0 z-20 flex w-0.5 -translate-x-1/2 items-center justify-center bg-[var(--accent)] outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
                      style={{ left: `${split()}%` }}
                    >
                      <div class="flex size-9 items-center justify-center rounded-full border border-[var(--accent)] bg-[var(--surface-elevated)] text-[var(--accent)] shadow-[0_4px_14px_rgba(0,0,0,0.18)]">
                        <span class="i-lucide-move-horizontal block size-4" />
                      </div>
                    </div>
                  </div>
                )
              })()}
            </Show>

            <Show when={mode() === 'side'}>
              <div class="grid grid-cols-1 divide-y divide-[var(--border)] md:grid-cols-2 md:divide-x md:divide-y-0">
                <div class="flex flex-col">
                  <div class="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface)]/70 px-4 py-2 font-mono text-[11px]">
                    <span class="font-semibold text-[var(--accent)]">Maple Mono</span>
                    <span class="tabular-nums text-[var(--subtle)]">{baseSizePx}px</span>
                  </div>
                  <div
                    ref={leftScrollEl}
                    onScroll={() => syncScroll('left')}
                    class="h-[360px] overflow-auto bg-[var(--surface)] p-5"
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
                <div class="flex flex-col">
                  <div class="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface-elevated)]/70 px-4 py-2 font-mono text-[11px]">
                    <span class="font-semibold text-[var(--ink)]">{activeFont().label}</span>
                    <span class="tabular-nums text-[var(--subtle)]">
                      {rightSizePx()}px
                      {isRightFallback() ? ` · ${t('features.fontLoadFallback')}` : ''}
                    </span>
                  </div>
                  <div
                    ref={rightScrollEl}
                    onScroll={() => syncScroll('right')}
                    class="h-[360px] overflow-auto bg-[var(--surface-elevated)]/60 p-5"
                  >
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
            </Show>

            <Show when={mode() === 'toggle'}>
              <div class="space-y-3 p-5 sm:p-8">
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <span class="font-mono text-[12px] font-semibold text-[var(--accent)]">
                    {toggleShowsOther() ? `${activeFont().label} · ${rightSizePx()}px` : `Maple Mono · ${baseSizePx}px`}
                  </span>
                  <button
                    type="button"
                    onClick={() => setToggleShowsOther((v) => !v)}
                    class="pill-secondary h-8 cursor-pointer px-4 text-[11.5px]"
                  >
                    <span class="i-lucide-arrow-left-right text-[13px]" />
                    <span>{t('features.flipBtn')}</span>
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => setToggleShowsOther((v) => !v)}
                  class="block w-full cursor-pointer overflow-x-auto rounded-md border border-[var(--border)] bg-[var(--surface)]/70 p-5 text-left"
                >
                  <CodeHighlight
                    code={activeCode()}
                    lang={activeTab() === 'markdown' ? 'markdown' : 'code'}
                    showLineNumbers
                    class="leading-[1.82]"
                    style={toggleShowsOther() ? rightStyle() : mapleStyle()}
                  />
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
