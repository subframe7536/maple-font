import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import type { FontWidth } from '../data/features'
import { WIDTH_SAMPLES } from '../data/samples'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { buildHrefWithConfig } from '../lib/font-config'
import {
  LigatureTextarea,
  SampleCard,
  SampleCardControls,
  SampleCardHeader,
  SampleCardStage,
  SectionHeader,
  SegmentedControl,
  Slider,
  Switch,
} from './ui'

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
  const [fontSize, setFontSize] = createSignal(20)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [italic, setItalic] = createSignal(false)
  const [ligatures, setLigatures] = createSignal(true)
  const defaultText = () => `${t('specimen.sampleComment')}\n${DEFAULT_SPECIMEN_TEXT}`
  const [text, setText] = createSignal(defaultText)
  const hasCustomizations = () =>
    weight() !== 400
    || fontSize() !== 20
    || width() !== 'default'
    || italic()
    || !ligatures()
    || text() !== defaultText()
  const reset = () => {
    setWeight(400)
    setFontSize(20)
    setWidth('default')
    setItalic(false)
    setLigatures(true)
    setText(defaultText())
  }

  const specimenStyle = createMemo(() => ({
    '--ff': SPECIMEN_FONT_BY_WIDTH[width()],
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
      <div class="section-shell space-y-8">
        <div class="text-rail-x flex flex-wrap items-end justify-between gap-4 sm:gap-6">
          <SectionHeader
            inset={false}
            eyebrow={t('specimen.eyebrow')}
            title={t('specimen.title')}
          />

          <div class="inview-1 flex flex-wrap items-center gap-3">
            <a href={playgroundHref()} class="pill-accent-alt h-9 px-4 text-xs">
              <span>{t('inAction.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-sm" />
            </a>
            <a href={chooseHref()} class="pill-secondary h-9 px-4 text-xs">
              <span class="i-lucide-download text-sm" />
              <span>{t('specimen.useThisWidth')}</span>
            </a>
          </div>
        </div>

        {/* Animated wave-weight "Variable" display */}
        <div class="inview-2 text-rail flex overflow-hidden py-2">
          <div class="flex whitespace-nowrap font-mono text-[clamp(2.5rem,9vw,7.4rem)] leading-none tracking-tight text-accent-ink">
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

        <SampleCard class="inview-3">
          <SampleCardHeader>
            <div class="inline-flex min-h-8 items-center gap-2 font-mono text-xs font-medium text-muted">
              <span class="i-lucide-pencil shrink-0 text-xs text-subtle" />
              <span>{t('specimen.editableHint')}</span>
            </div>
          </SampleCardHeader>

          <SampleCardControls layout="flex" class="gap-y-3">
            {/* Keep sliders on their own row below xl so narrow widths never crowd Width/toggles */}
            <div class="grid w-full grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-2.5 sm:(flex flex-wrap gap-x-6 gap-y-2.5) xl:w-auto xl:flex-nowrap">
              <div class="contents sm:(flex min-w-[200px] flex-1 items-center gap-2.5) xl:flex-none">
                <span class="shrink-0 font-medium text-muted">
                  {t('specimen.weight')}
                </span>
                <div class="flex min-w-0 items-center gap-2.5 sm:flex-1 xl:flex-none">
                  <Slider
                    min={100}
                    max={800}
                    step={10}
                    value={weight()}
                    onValueChange={setWeight}
                    tone="accent"
                    ariaLabel={t('specimen.weight')}
                    class="min-w-0 flex-1 xl:w-28 xl:flex-none"
                  />
                  <span class="w-9 shrink-0 text-right font-semibold tabular-nums text-ink sm:w-8 sm:text-left">
                    {weight()}
                  </span>
                </div>
              </div>

              <div class="contents sm:(flex min-w-[200px] flex-1 items-center gap-2.5) xl:flex-none">
                <span class="shrink-0 font-medium text-muted">
                  {t('specimen.size')}
                </span>
                <div class="flex min-w-0 items-center gap-2.5 sm:flex-1 xl:flex-none">
                  <Slider
                    min={16}
                    max={64}
                    step={1}
                    value={fontSize()}
                    onValueChange={setFontSize}
                    ariaLabel={t('specimen.size')}
                    class="min-w-0 flex-1 xl:w-28 xl:flex-none"
                  />
                  <span class="w-9 shrink-0 text-right font-semibold tabular-nums text-ink sm:w-8 sm:text-left">
                    {fontSize()}px
                  </span>
                </div>
              </div>
            </div>

            <div class="flex w-full flex-wrap items-center gap-x-5 gap-y-2.5 xl:w-auto xl:flex-1">
              <div class="flex w-full items-center gap-2.5 sm:w-auto">
                <span class="shrink-0 font-medium text-muted">
                  {t('specimen.width')}
                </span>
                <SegmentedControl<FontWidth>
                  ariaLabel={t('specimen.width')}
                  value={width()}
                  onValueChange={setWidth}
                  class="flex-1 sm:w-auto sm:flex-none"
                  options={WIDTH_SAMPLES.map((item) => ({
                    value: item.id,
                    label: t(item.labelKey),
                    style: { '--ff': SPECIMEN_FONT_BY_WIDTH[item.id] },
                  }))}
                />
              </div>

              <label class="flex cursor-pointer items-center gap-2 font-medium text-muted select-none">
                <Switch
                  checked={italic()}
                  onCheckedChange={setItalic}
                  surface="surface"
                />
                <span>{t('specimen.italic')}</span>
              </label>

              <label class="flex cursor-pointer items-center gap-2 font-medium text-muted select-none">
                <Switch
                  checked={ligatures()}
                  onCheckedChange={setLigatures}
                  surface="surface"
                />
                <span>{t('specimen.ligatures')}</span>
              </label>

              <Show when={hasCustomizations()}>
                <button
                  type="button"
                  onClick={reset}
                  class="ml-auto cursor-pointer font-mono text-xs text-subtle underline decoration-border-strong underline-offset-4 transition-colors hover:text-ink"
                >
                  {t('playground.reset')}
                </button>
              </Show>
            </div>
          </SampleCardControls>

          <SampleCardStage class="overflow-hidden">
            <LigatureTextarea
              mode="auto"
              rows={1}
              wrap="soft"
              value={text()}
              onInput={setText}
              ariaLabel={t('specimen.editableHint')}
              class="leading-normal"
              style={specimenStyle()}
            />
          </SampleCardStage>
        </SampleCard>
      </div>
    </section>
  )
}
