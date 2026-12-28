import type { JSX } from '@solidjs/web'
import { For, createMemo, createSignal } from 'solid-js'

import type { FontWidth } from '../data/features'
import { WIDTH_SAMPLES } from '../data/samples'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { buildHrefWithConfig } from '../lib/font-config'
import { LigatureTextarea, SectionHeader, SegmentedControl, Slider, Switch } from './ui'

const WAVE_CHARS = Array.from('Variable')
const DEFAULT_SPECIMEN_TEXT = `const tasks = ["build", "test", "deploy"];
const queue = tasks.filter(task => task !== "deploy");

if (queue.length >= 1 && queue.length <= 3) {
  console.log("[TODO] " + queue.join(" -> "));
}`

const SPECIMEN_FONT_BY_WIDTH: Record<FontWidth, string> = {
  default:
    '"Maple Mono VF", "Maple Mono CJK CN", "Maple Mono CJK TC", "Maple Mono CJK JP", "Maple Mono CJK KR", "Maple Mono CJK Subset", monospace',
  narrow:
    '"Maple Mono NR VF", "Maple Mono VF", "Maple Mono CJK CN NR", "Maple Mono CJK TC NR", "Maple Mono CJK JP NR", "Maple Mono CJK KR NR", "Maple Mono CJK Subset NR", "Maple Mono CJK CN", "Maple Mono CJK Subset", monospace',
  slim: '"Maple Mono SL VF", "Maple Mono VF", "Maple Mono CJK CN SL", "Maple Mono CJK TC SL", "Maple Mono CJK JP SL", "Maple Mono CJK KR SL", "Maple Mono CJK Subset SL", "Maple Mono CJK CN", "Maple Mono CJK Subset", monospace',
}

export function SpecimenSection(): JSX.Element {
  const { locale, t } = useI18n()
  const [weight, setWeight] = createSignal(400)
  const [fontSize, setFontSize] = createSignal(28)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [italic, setItalic] = createSignal(false)
  const [ligatures, setLigatures] = createSignal(true)
  const [text, setText] = createSignal(DEFAULT_SPECIMEN_TEXT)

  const specimenStyle = createMemo(() => ({
    'font-family': SPECIMEN_FONT_BY_WIDTH[width()],
    'font-size': `${fontSize()}px`,
    'font-weight': String(weight()),
    'font-variation-settings': `"wght" ${weight()}`,
    'font-style': italic() ? 'italic' : 'normal',
    'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
  }))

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
    <section id="variable" class="editorial-section">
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
            <For each={WAVE_CHARS} keyed={false}>
              {(char, index) => (
                <span
                  class="animate-wave-weight"
                  style={{ 'animation-delay': `${index * 0.2}s` }}
                >
                  {char()}
                </span>
              )}
            </For>
          </div>
        </div>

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
          </div>
        </div>
      </div>
    </section>
  )
}
