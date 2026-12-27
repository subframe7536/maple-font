import { Combobox } from 'brace-ui/combobox'
import type { JSX } from '@solidjs/web'
import { For, createMemo, createSignal } from 'solid-js'

import { FEATURE_PREVIEW_TABS } from '../data/samples'
import { useI18n } from '../i18n'
import { CodeHighlight } from './CodeHighlight'
import { PillTab, PillTabsList, SectionHeader, TabsPanel, TabsRoot } from './ui'

interface FontCompareOption {
  value: string
  label: string
  meta: string
  family: string
  features?: string
}

const MAPLE_FONT_FAMILY = '"Maple Mono VF", "Maple Mono CJK Subset", monospace'

const FONT_COMPARE_OPTIONS: readonly FontCompareOption[] = [
  {
    value: 'jetbrains',
    label: 'JetBrains Mono',
    meta: 'Local',
    family: '"JetBrains Mono", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'fira',
    label: 'Fira Code',
    meta: 'Local',
    family: '"Fira Code", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'cascadia',
    label: 'Cascadia Code',
    meta: 'Local',
    family: '"Cascadia Code", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'geist',
    label: 'Geist Mono',
    meta: 'Local',
    family: '"Geist Mono", ui-monospace, monospace',
  },
  {
    value: 'commit',
    label: 'Commit Mono',
    meta: 'Local',
    family: '"Commit Mono", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'monaspace',
    label: 'Monaspace Neon',
    meta: 'Local',
    family: '"Monaspace Neon", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'iosevka',
    label: 'Iosevka',
    meta: 'Local',
    family: '"Iosevka", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'victor',
    label: 'Victor Mono',
    meta: 'Local',
    family: '"Victor Mono", ui-monospace, monospace',
    features: '"calt" 1',
  },
  {
    value: 'hack',
    label: 'Hack',
    meta: 'Local',
    family: '"Hack", ui-monospace, monospace',
  },
  {
    value: 'source-code',
    label: 'Source Code Pro',
    meta: 'Local',
    family: '"Source Code Pro", ui-monospace, monospace',
  },
  {
    value: 'ibm-plex',
    label: 'IBM Plex Mono',
    meta: 'Local',
    family: '"IBM Plex Mono", ui-monospace, monospace',
  },
  {
    value: 'ubuntu',
    label: 'Ubuntu Mono',
    meta: 'Local',
    family: '"Ubuntu Mono", ui-monospace, monospace',
  },
  {
    value: 'sf-mono',
    label: 'SF Mono / Menlo',
    meta: 'System',
    family: '"SF Mono", Menlo, ui-monospace, monospace',
  },
  {
    value: 'consolas',
    label: 'Consolas',
    meta: 'System',
    family: 'Consolas, ui-monospace, monospace',
  },
  {
    value: 'courier',
    label: 'Courier New',
    meta: 'System',
    family: '"Courier New", ui-monospace, monospace',
  },
]

const DEFAULT_COMPARE_OPTION: FontCompareOption = {
  value: 'jetbrains',
  label: 'JetBrains Mono',
  meta: 'Local',
  family: '"JetBrains Mono", ui-monospace, monospace',
  features: '"calt" 1',
}

export function FeaturesSection(): JSX.Element {
  const { t } = useI18n()
  const [selectedFont, setSelectedFont] = createSignal<FontCompareOption>(DEFAULT_COMPARE_OPTION)
  const [split, setSplit] = createSignal(50)
  const [dragging, setDragging] = createSignal(false)

  const activeFont = createMemo(() => selectedFont() ?? DEFAULT_COMPARE_OPTION)

  const updateSplitFromClientX = (stage: HTMLElement, clientX: number) => {
    const rect = stage.getBoundingClientRect()
    if (rect.width <= 0) {
      return
    }
    const next = ((clientX - rect.left) / rect.width) * 100
    setSplit(Math.max(4, Math.min(96, next)))
  }

  return (
    <section id="compare" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-10">
        <SectionHeader
          eyebrow={t('features.eyebrow')}
          title={t('features.title')}
          copy={t('features.copy')}
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Full-width multi-tab before/after font comparison slider */}
        <TabsRoot defaultValue="markdown" class="inview-2 specimen-card w-full overflow-hidden">
          <div class="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-5 py-3">
            <div class="max-w-full overflow-x-auto">
              <PillTabsList>
                <For each={FEATURE_PREVIEW_TABS}>
                  {(tab) => <PillTab value={tab.id}>{tab.label}</PillTab>}
                </For>
              </PillTabsList>
            </div>

            <Combobox.Root<FontCompareOption>
              items={FONT_COMPARE_OPTIONS}
              value={activeFont()}
              onValueChange={(next) => {
                if (next) {
                  setSelectedFont(next)
                }
              }}
              itemToStringLabel={(item) => item.label}
              itemToStringValue={(item) => item.value}
              isItemEqualToValue={(a, b) => a.value === b.value}
            >
              <Combobox.InputGroup class="relative flex h-9 w-full items-center rounded-full border border-[var(--pill-track-border)] bg-[var(--pill-track-bg)] px-3 shadow-[0_1px_2px_rgba(0,0,0,0.06)] transition-colors focus-within:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)]) sm:w-56">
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
                  <Combobox.Popup class="min-w-60 origin-top data-[side=top]:origin-bottom rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface-elevated)] p-1 text-[var(--ink)] shadow-[0_10px_28px_rgba(0,0,0,0.22)] [transition-property:opacity,transform] duration-160 ease-out data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5">
                    <Combobox.Empty class="px-3 py-2 font-mono text-[12px] text-[var(--subtle)] empty:hidden">
                      {t('features.fontSearchEmpty')}
                    </Combobox.Empty>
                    <Combobox.List class="max-h-72 overflow-y-auto outline-none">
                      {(item: FontCompareOption) => (
                        <Combobox.Item
                          value={item}
                          class="flex cursor-pointer items-center justify-between gap-3 rounded-[6px] px-2.5 py-1.5 font-mono text-[12px] text-[var(--muted)] outline-none select-none transition-colors data-[highlighted]:(bg-[var(--surface)] text-[var(--ink)]) data-[selected]:(font-medium text-[var(--ink)])"
                        >
                          <span class="flex min-w-0 items-center gap-2">
                            <Combobox.ItemIndicator class="flex size-3.5 shrink-0 items-center justify-center text-[var(--accent)]">
                              <span class="i-lucide-check block size-3.5" />
                            </Combobox.ItemIndicator>
                            <span class="truncate" style={{ 'font-family': item.family }}>
                              {item.label}
                            </span>
                          </span>
                          <span class="shrink-0 text-[10px] text-[var(--subtle)]">{item.meta}</span>
                        </Combobox.Item>
                      )}
                    </Combobox.List>
                  </Combobox.Popup>
                </Combobox.Positioner>
              </Combobox.Portal>
            </Combobox.Root>
          </div>

          <For each={FEATURE_PREVIEW_TABS}>
            {(tab) => {
              let stageRef: HTMLDivElement | undefined

              const onPointerDown = (ev: PointerEvent) => {
                if (!stageRef) {
                  return
                }
                setDragging(true)
                stageRef.setPointerCapture(ev.pointerId)
                updateSplitFromClientX(stageRef, ev.clientX)
              }

              const onPointerMove = (ev: PointerEvent) => {
                if (!dragging() || !stageRef) {
                  return
                }
                updateSplitFromClientX(stageRef, ev.clientX)
              }

              const onPointerUp = (ev: PointerEvent) => {
                if (!stageRef) {
                  return
                }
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
                } else if (ev.key === 'Home') {
                  ev.preventDefault()
                  setSplit(4)
                } else if (ev.key === 'End') {
                  ev.preventDefault()
                  setSplit(96)
                }
              }

              return (
                <TabsPanel value={tab.id} class="[[hidden]]:hidden">
                  <div
                    ref={stageRef}
                    class="relative h-[440px] cursor-ew-resize overflow-hidden select-none sm:h-[476px] lg:h-[496px]"
                    onPointerDown={onPointerDown}
                    onPointerMove={onPointerMove}
                    onPointerUp={onPointerUp}
                    onPointerCancel={onPointerUp}
                  >
                    {/* Right layer: selected comparison monospace font */}
                    <div class="absolute inset-0 overflow-hidden bg-[var(--surface-elevated)]/65 p-6 sm:p-8 lg:p-10">
                      <div class="mb-4 font-mono text-[11px] text-[var(--subtle)]">{tab.filename}</div>
                      <CodeHighlight
                        code={tab.code}
                        lang={tab.id === 'markdown' ? 'markdown' : 'code'}
                        showLineNumbers
                        class="overflow-hidden text-[14px] leading-[1.85] sm:text-[14.5px]"
                        style={{
                          'font-family': activeFont().family,
                          'font-feature-settings': activeFont().features ?? 'normal',
                        }}
                      />
                    </div>

                    {/* Left clipped layer: Maple Mono */}
                    <div
                      class="pointer-events-none absolute inset-0 overflow-hidden bg-[var(--surface)] p-6 sm:p-8 lg:p-10"
                      style={{ 'clip-path': `inset(0 ${100 - split()}% 0 0)` }}
                    >
                      <div class="mb-4 font-mono text-[11px] text-[var(--subtle)]">{tab.filename}</div>
                      <CodeHighlight
                        code={tab.code}
                        lang={tab.id === 'markdown' ? 'markdown' : 'code'}
                        showLineNumbers
                        class="overflow-hidden text-[14px] leading-[1.85] sm:text-[14.5px]"
                        style={{
                          'font-family': MAPLE_FONT_FAMILY,
                          'font-feature-settings': '"calt" 1',
                        }}
                      />
                    </div>

                    {/* Corner labels for clarity */}
                    <span
                      aria-hidden="true"
                      class="pointer-events-none absolute bottom-4 left-4 z-10 rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/88 px-3 py-1 font-mono text-[11px] font-semibold text-[var(--accent)] backdrop-blur-[2px]"
                    >
                      Maple Mono
                    </span>
                    <span
                      aria-hidden="true"
                      class="pointer-events-none absolute right-4 bottom-4 z-10 rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/88 px-3 py-1 font-mono text-[11px] font-medium text-[var(--muted)] backdrop-blur-[2px]"
                    >
                      {activeFont().label}
                    </span>

                    {/* Draggable split divider & handle */}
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
                      <div class="flex size-9 items-center justify-center rounded-full border border-[var(--accent)] bg-[var(--surface-elevated)] text-[var(--accent)] shadow-[0_4px_14px_rgba(0,0,0,0.18)] transition-transform hover:scale-105">
                        <span class="i-lucide-move-horizontal block size-4" />
                      </div>
                    </div>
                  </div>
                </TabsPanel>
              )
            }}
          </For>
        </TabsRoot>
      </div>
    </section>
  )
}
