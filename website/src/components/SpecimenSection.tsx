import type { JSX } from '@solidjs/web'
import { For, createEffect, createMemo, createSignal } from 'solid-js'

import type { FontWidth } from '../data/features'
import { WIDTH_SAMPLES } from '../data/samples'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { buildHrefWithConfig } from '../lib/font-config'
import { LigatureTextarea, SectionHeader, SegmentedControl, Slider, Switch } from './ui'

const WAVE_TEXT = 'Variable'
const DEFAULT_SPECIMEN_TEXT = 'Smooth your agent flow -> => !== === [TODO]'
const WIDTH_COMPARE_SAMPLE =
  'export const check = (n: number) => n >= 0 && n !== 8070 ? "ready => 0xA12" : "retry";'

const SPECIMEN_FONT_BY_WIDTH: Record<FontWidth, string> = {
  default:
    '"Maple Mono VF", "Maple Mono CJK Subset", "Maple Mono CJK CN", "Maple Mono CJK TC", "Maple Mono CJK JP", "Maple Mono CJK KR", monospace',
  narrow:
    '"Maple Mono NR VF", "Maple Mono VF", "Maple Mono CJK Subset", "Maple Mono CJK CN", "Maple Mono CJK TC", "Maple Mono CJK JP", "Maple Mono CJK KR", monospace',
  slim: '"Maple Mono SL VF", "Maple Mono VF", "Maple Mono CJK Subset", "Maple Mono CJK CN", "Maple Mono CJK TC", "Maple Mono CJK JP", "Maple Mono CJK KR", monospace',
}

const WIDTH_FAMILY_NAME: Record<FontWidth, string> = {
  default: 'Maple Mono',
  narrow: 'Maple Mono NR',
  slim: 'Maple Mono SL',
}

const WIDTH_DESC_KEY = {
  default: 'specimen.widthDefaultDesc',
  narrow: 'specimen.widthNarrowDesc',
  slim: 'specimen.widthSlimDesc',
} as const

export function SpecimenSection(): JSX.Element {
  const { locale, t } = useI18n()
  const [weight, setWeight] = createSignal(400)
  const [fontSize, setFontSize] = createSignal(28)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [italic, setItalic] = createSignal(false)
  const [ligatures, setLigatures] = createSignal(true)
  const [text, setText] = createSignal(DEFAULT_SPECIMEN_TEXT)
  const [rowWidthPx, setRowWidthPx] = createSignal(640)
  const [compareBoxEl, setCompareBoxEl] = createSignal<HTMLDivElement | undefined>()

  createEffect(
    () => compareBoxEl(),
    (el) => {
      if (typeof window === 'undefined' || !el) return
      const update = () => {
        setRowWidthPx(Math.max(200, el.clientWidth))
      }
      update()
      const ro = new ResizeObserver(update)
      ro.observe(el)
      return () => ro.disconnect()
    },
  )

  const compareFontSize = 14
  const colsForWidth = (units: number) =>
    Math.max(16, Math.floor(rowWidthPx() / (compareFontSize * (units / 1000))))

  const specimenStyle = () => ({
    'font-family': SPECIMEN_FONT_BY_WIDTH[width()],
    'font-size': `${fontSize()}px`,
    'font-weight': String(weight()),
    'font-variation-settings': `"wght" ${weight()}`,
    'font-style': italic() ? 'italic' : 'normal',
    'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
  })

  const compareRowStyle = (id: FontWidth) => ({
    'font-family': SPECIMEN_FONT_BY_WIDTH[id],
    'font-size': `${compareFontSize}px`,
    'font-weight': String(weight()),
    'font-variation-settings': `"wght" ${weight()}`,
    'font-style': italic() ? 'italic' : 'normal',
    'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
  })

  const chooseHref = createMemo(() =>
    buildHrefWithConfig(buildChoosePath(locale()), {
      selection: { width: width(), ligature: ligatures() },
      preview: { weight: weight(), italic: italic() },
    }),
  )
  const playgroundHref = createMemo(() =>
    buildHrefWithConfig(buildPlaygroundPath(locale()), {
      selection: { width: width(), ligature: ligatures() },
      preview: { weight: weight(), italic: italic() },
    }),
  )

  return (
    <section id="variable" class="editorial-rule py-24 sm:py-28">
      <div class="section-shell space-y-12">
        <div class="flex flex-wrap items-end justify-between gap-6">
          <SectionHeader
            eyebrow={t('specimen.eyebrow')}
            title={t('specimen.title')}
            copy={t('specimen.copy')}
            class="max-w-[58ch]"
            copyClass="max-w-[56ch]"
          />

          <div class="inview-1 flex flex-wrap items-center gap-3">
            <a href={playgroundHref()} class="pill-secondary h-9 px-4 text-[12px]">
              <span>{t('inAction.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-[13px]" />
            </a>
            <a href={chooseHref()} class="pill-primary h-9 px-4 text-[12px]">
              <span class="i-lucide-download text-[13px]" />
              <span>{t('specimen.useThisWidth')}</span>
            </a>
          </div>
        </div>

        {/* Animated wave-weight "Variable" display */}
        <div class="inview-2 flex overflow-hidden py-2">
          <div class="flex whitespace-nowrap font-mono text-[clamp(2.5rem,9vw,7.4rem)] leading-[1.06] tracking-[-0.02em] text-[var(--accent)]">
            <For each={WAVE_TEXT.split('')}>
              {(char, index) => (
                <span
                  class="animate-wave-weight"
                  style={{ 'animation-delay': `${index() * 0.2}s` }}
                >
                  {char}
                </span>
              )}
            </For>
          </div>
        </div>

        {/* Live specimen + synchronized 3-width column & wrap density comparison */}
        <div class="inview-3 specimen-card overflow-hidden">
          <div class="flex flex-wrap items-center justify-between gap-x-8 gap-y-4 border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-6 py-4">
            <div class="flex flex-wrap items-center gap-x-7 gap-y-4">
              <div class="flex items-center gap-3">
                <span class="font-mono text-[12px] font-medium text-[var(--muted)]">
                  {t('specimen.weight')}
                </span>
                <Slider
                  min={100}
                  max={800}
                  step={10}
                  value={weight()}
                  onValueChange={setWeight}
                  ariaLabel={t('specimen.weight')}
                  class="w-32 sm:w-40"
                />
                <span class="w-9 font-mono text-[12px] font-semibold tabular-nums text-[var(--ink)]">
                  {weight()}
                </span>
              </div>

              <div class="flex items-center gap-3">
                <span class="font-mono text-[12px] font-medium text-[var(--muted)]">
                  {t('specimen.size')}
                </span>
                <Slider
                  min={16}
                  max={64}
                  step={1}
                  value={fontSize()}
                  onValueChange={setFontSize}
                  ariaLabel={t('specimen.size')}
                  class="w-32 sm:w-40"
                />
                <span class="w-10 font-mono text-[12px] font-semibold tabular-nums text-[var(--ink)]">
                  {fontSize()}px
                </span>
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
              <div class="flex items-center gap-2.5">
                <span class="font-mono text-[12px] font-medium text-[var(--muted)]">
                  {t('specimen.width')}
                </span>
                <SegmentedControl<FontWidth>
                  ariaLabel={t('specimen.width')}
                  value={width()}
                  onValueChange={setWidth}
                  options={WIDTH_SAMPLES.map((item) => ({
                    value: item.id,
                    label: t(item.labelKey),
                    style: { 'font-family': SPECIMEN_FONT_BY_WIDTH[item.id] },
                  }))}
                />
              </div>

              <label class="flex cursor-pointer items-center gap-2 font-mono text-[12px] text-[var(--muted)] select-none">
                <Switch
                  checked={italic()}
                  onCheckedChange={setItalic}
                  surface="surface"
                />
                <span>{t('specimen.italic')}</span>
              </label>

              <label class="flex cursor-pointer items-center gap-2 font-mono text-[12px] text-[var(--muted)] select-none">
                <Switch
                  checked={ligatures()}
                  onCheckedChange={setLigatures}
                  surface="surface"
                />
                <span>{t('specimen.ligatures')}</span>
              </label>
            </div>
          </div>

          <div class="overflow-hidden px-6 py-7 sm:px-9 sm:py-9">
            <LigatureTextarea
              mode="auto"
              rows={1}
              wrap="soft"
              value={text()}
              onInput={setText}
              ariaLabel={t('specimen.editableHint')}
              class="leading-[1.45]"
              style={specimenStyle()}
            />
            <div class="mt-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-1 font-mono text-[11px] font-light text-[var(--subtle)]">
              <p class="m-0">{t('specimen.editableHint')}</p>
              <p class="m-0 tabular-nums">
                {WIDTH_FAMILY_NAME[width()]} · {WIDTH_SAMPLES.find((s) => s.id === width())?.units}u
              </p>
            </div>
          </div>

          {/* Synchronized 3-width line-wrap & real column capacity comparison */}
          <div class="divide-y divide-[var(--border)] border-t border-[var(--border)] bg-[var(--bg)]/45">
            <For each={WIDTH_SAMPLES}>
              {(item, idx) => (
                <button
                  type="button"
                  onClick={() => setWidth(item.id)}
                  class={`flex w-full cursor-pointer flex-col gap-2 px-6 py-4 text-left transition-colors hover:bg-[var(--surface-elevated)]/60 sm:flex-row sm:items-start sm:gap-6 sm:px-9 ${
                    width() === item.id ? 'bg-[var(--surface-elevated)]/85' : ''
                  }`}
                >
                  <div class="flex shrink-0 flex-col gap-0.5 sm:w-52">
                    <div class="flex items-baseline justify-between gap-2 sm:justify-start">
                      <span
                        class={`font-mono text-[13px] font-semibold ${
                          width() === item.id ? 'text-[var(--accent)]' : 'text-[var(--ink)]'
                        }`}
                      >
                        {WIDTH_FAMILY_NAME[item.id]}
                      </span>
                      <span class="font-mono text-[11px] font-semibold tabular-nums text-[var(--accent)]">
                        ~{colsForWidth(item.units)} cols
                      </span>
                    </div>
                    <span class="font-mono text-[11px] text-[var(--subtle)]">
                      {t(WIDTH_DESC_KEY[item.id])}
                    </span>
                  </div>
                  <div
                    ref={(el) => {
                      if (idx() === 0) setCompareBoxEl(el)
                    }}
                    class="min-w-0 flex-1 whitespace-pre-wrap break-words leading-[1.6] text-[var(--ink)]"
                    style={compareRowStyle(item.id)}
                  >
                    {WIDTH_COMPARE_SAMPLE}
                  </div>
                </button>
              )}
            </For>
          </div>
          <div class="border-t border-[var(--border)] bg-[var(--surface-elevated)]/55 px-6 py-2.5 sm:px-9">
            <p class="m-0 font-mono text-[11px] font-light text-[var(--muted)]">
              {t('specimen.widthNote')}
            </p>
          </div>
        </div>
      </div>
    </section>
  )
}
