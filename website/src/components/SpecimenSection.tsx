import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import type { FontWidth } from '../data/features'
import { WIDTH_SAMPLES } from '../data/samples'
import { useI18n } from '../i18n'
import { SectionHeader, SegmentedControl, Slider, Switch } from './ui'

const WAVE_TEXT = 'Variable'
const DEFAULT_SPECIMEN_TEXT = 'Smooth your agent flow -> => !== === [TODO]'
const WIDTH_COMPARE_SAMPLE = 'const maple = 0123456789 ->'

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

export function SpecimenSection(): JSX.Element {
  const { t } = useI18n()
  const [weight, setWeight] = createSignal(400)
  const [fontSize, setFontSize] = createSignal(28)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [italic, setItalic] = createSignal(false)
  const [ligatures, setLigatures] = createSignal(true)
  const [text, setText] = createSignal(DEFAULT_SPECIMEN_TEXT)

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
    'font-weight': String(weight()),
    'font-variation-settings': `"wght" ${weight()}`,
    'font-style': italic() ? 'italic' : 'normal',
    'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
  })

  return (
    <section id="variable" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-14">
        {/* Section 01 Header */}
        <SectionHeader
          eyebrow={t('specimen.eyebrow')}
          title={t('specimen.title')}
          copy={t('specimen.copy')}
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Exact maple-font-page animated wave-weight "Variable" display — zero scrollbar */}
        <div class="inview-1 flex overflow-hidden py-3">
          <div class="flex whitespace-nowrap font-mono text-[clamp(2.5rem,9.4vw,8.2rem)] leading-[1.08] tracking-[-0.02em] text-[var(--accent)]">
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

        {/* Single-line editable live specimen (Weight + Size sliders, zero scrollbars) */}
        <div class="inview-2 specimen-card overflow-hidden">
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
                  tone="ink"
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
                  tone="ink"
                  surface="surface"
                />
                <span>{t('specimen.ligatures')}</span>
              </label>
            </div>
          </div>

          <div class="overflow-hidden px-6 py-8 sm:px-9 sm:py-10">
            <div class="grid grid-cols-[minmax(0,1fr)]">
              <div
                aria-hidden="true"
                class="maple-editor-code pointer-events-none invisible col-start-1 row-start-1 min-h-[1.45em] min-w-0 whitespace-pre-wrap break-words font-mono leading-[1.45]"
                style={specimenStyle()}
              >
                {text().endsWith('\n') ? `${text()}\u200b` : text() || '\u200b'}
              </div>
              <textarea
                rows={1}
                wrap="soft"
                value={text()}
                onInput={(e) => setText(e.currentTarget.value)}
                spellcheck={false}
                aria-label={t('specimen.editableHint')}
                class="maple-editor-code col-start-1 row-start-1 m-0 block h-full min-w-0 w-full resize-none overflow-hidden whitespace-pre-wrap break-words border-0 bg-transparent p-0 font-mono leading-[1.45] text-[var(--ink)] outline-none"
                style={specimenStyle()}
              />
            </div>
            <div class="mt-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-1 font-mono text-[11px] font-light text-[var(--subtle)]">
              <p class="m-0">{t('specimen.editableHint')}</p>
              <p class="m-0 tabular-nums">
                {WIDTH_FAMILY_NAME[width()]} · {WIDTH_SAMPLES.find((s) => s.id === width())?.units}u
              </p>
            </div>
          </div>

          <div class="divide-y divide-[var(--border)] border-t border-[var(--border)] bg-[var(--bg)]/45">
            <For each={WIDTH_SAMPLES}>
              {(item) => (
                <button
                  type="button"
                  onClick={() => setWidth(item.id)}
                  class={`flex w-full flex-col gap-1.5 px-6 py-3.5 text-left transition-colors hover:bg-[var(--surface-elevated)]/60 sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:px-9 ${
                    width() === item.id ? 'bg-[var(--surface-elevated)]/80' : ''
                  }`}
                >
                  <div class="flex shrink-0 items-baseline gap-2.5 sm:w-52">
                    <span
                      class={`font-mono text-[13px] font-semibold ${
                        width() === item.id ? 'text-[var(--accent)]' : 'text-[var(--ink)]'
                      }`}
                    >
                      {WIDTH_FAMILY_NAME[item.id]}
                    </span>
                    <span class="font-mono text-[11px] tabular-nums text-[var(--muted)]">
                      {t(item.labelKey)} · {item.units}u
                    </span>
                  </div>
                  <span
                    class="overflow-hidden whitespace-nowrap text-[14px] leading-[1.4] text-[var(--ink)] sm:text-[17px]"
                    style={compareRowStyle(item.id)}
                  >
                    {WIDTH_COMPARE_SAMPLE}
                  </span>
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
