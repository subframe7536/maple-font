import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import { useI18n } from '../i18n'
import { TypewriterText, TYPEWRITER_SPEED } from './TypewriterText'
import { PillTab, PillTabsList, SectionHeader, Switch, TabsRoot } from './ui'

// Exact rows from maple-font-page's generic-ligature.tsx
const GENERIC_LIGATURE_ROWS: readonly (readonly string[])[] = [
  ['<>', '??', '!==', '...', '|->'],
  ['<!--', '++', '!!', '~>', '</>'],
  ['<=', '###', ':=', '<==>', '|>'],
]

interface ArrowToken {
  text: string
  tone?: 'ink' | 'muted' | 'accent' | 'sage'
}

// Varied asymmetric mix of short, medium, and extra-long genuine infinite arrow ligatures
// so bar dividers sit at irregular intervals with no repetitive column rhythm.
const STATIC_ARROW_TOKENS: readonly ArrowToken[] = [
  { text: '|--|----->', tone: 'ink' },
  { text: '=>', tone: 'accent' },
  { text: '=====|', tone: 'ink' },
  { text: '<-', tone: 'muted' },
  { text: '<------->', tone: 'ink' },
  { text: '|->', tone: 'sage' },
  { text: '~~~~~~~~~', tone: 'ink' },
  { text: '|-----|-->', tone: 'ink' },
  { text: '==|', tone: 'accent' },
  { text: '|----|---|-->', tone: 'ink' },
  { text: '~>', tone: 'muted' },
  { text: '<==|=====', tone: 'ink' },
  { text: '|===>', tone: 'sage' },
  { text: '--|----|---|', tone: 'ink' },
  { text: '<->', tone: 'muted' },
  { text: '|===|==|', tone: 'ink' },
  { text: '~~~>', tone: 'accent' },
  { text: '~~~~~~~~~~~', tone: 'ink' },
  { text: '<===|', tone: 'muted' },
  { text: '<~~~~~~~>', tone: 'ink' },
  { text: '->', tone: 'accent' },
  { text: '<-----|---|', tone: 'ink' },
  { text: '|==|', tone: 'sage' },
  { text: '|--|----|------>', tone: 'ink' },
  { text: '---|', tone: 'muted' },
  { text: '====|==|====|', tone: 'ink' },
  { text: '~~>', tone: 'sage' },
  { text: '|---|--|------|', tone: 'ink' },
  { text: '<--|', tone: 'accent' },
  { text: '-----|---|----|--->', tone: 'ink' },
  { text: '===>', tone: 'muted' },
  { text: '<~~~~~~~~>', tone: 'ink' },
  { text: '<---', tone: 'sage' },
  { text: '|==|=====|===>', tone: 'ink' },
  { text: '<~~~>', tone: 'accent' },
  { text: '<==|====|==|====>', tone: 'ink' },
  { text: '---->', tone: 'muted' },
  { text: '~~~~~~~~~~~~~~~>', tone: 'ink' },
  { text: '<-----------|', tone: 'ink' },
  { text: '<====', tone: 'sage' },
  { text: '|--|--->', tone: 'accent' },
]

const ARROW_TONE_CLASS: Record<NonNullable<ArrowToken['tone']>, string> = {
  ink: 'text-[var(--ink)]',
  muted: 'text-[var(--muted)]',
  accent: 'text-[var(--accent)]',
  sage: 'text-[var(--sage)]',
}

export function ArrowsSection(): JSX.Element {
  const { t } = useI18n()
  const [calt, setCalt] = createSignal<'1' | '0'>('1')
  const [cv01, setCv01] = createSignal(true)
  const [italicOn, setItalicOn] = createSignal(true)
  const [cv04, setCv04] = createSignal(true)
  const [zeroOn, setZeroOn] = createSignal(true)
  const [tagOn, setTagOn] = createSignal(true)
  const [connOn, setConnOn] = createSignal(true)
  const [gtsOn, setGtsOn] = createSignal(true)

  return (
    <section id="arrows" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-16">
        {/* Section header */}
        <SectionHeader
          eyebrow={t('arrows.eyebrow')}
          title={t('arrows.title')}
          copy={t('arrows.copy')}
          dotTone="sage"
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Exact maple-font-page GenericLigature tabs with animated Tabs.Indicator */}
        <div class="inview-1 ligature-container space-y-10">
          <TabsRoot
            value={calt()}
            onValueChange={(val) => {
              if (val === '1' || val === '0') {
                setCalt(val)
              }
            }}
            class="w-fit"
          >
            <PillTabsList title="Click to toggle the features: calt">
              <PillTab value="1" class="px-4 py-1.5 text-[12px]">
                Ligature ON
              </PillTab>
              <PillTab value="0" class="px-4 py-1.5 text-[12px]">
                Ligature OFF
              </PillTab>
            </PillTabsList>
          </TabsRoot>

          <div
            class="ligature-display flex flex-col gap-5 overflow-hidden font-mono leading-[1.12] text-[var(--subtle)]/55 transition-colors duration-250"
            style={{
              'font-feature-settings': `"calt" ${calt()}`,
              'font-variant-ligatures': calt() === '1' ? 'contextual' : 'none',
            }}
          >
            <For each={GENERIC_LIGATURE_ROWS}>
              {(row, i) => (
                <div class="whitespace-nowrap">
                  <For each={row}>
                    {(item, j) => {
                      const char = () => (j() ? String.fromCharCode(97 + i() * 4 + j() - 1) : '')
                      return (
                        <>
                          {char()}
                          <span
                            class={
                              calt() === '1'
                                ? 'text-[var(--accent)] transition-colors duration-250'
                                : 'text-[var(--ink)]/70 transition-colors duration-250'
                            }
                          >
                            {item}
                          </span>
                        </>
                      )
                    }}
                  </For>
                </div>
              )}
            </For>
          </div>
        </div>

        {/* Distinct Glyphs, Smooth Design cards (from maple-font-page) */}
        <div class="pt-2">
          <div class="grid grid-cols-1 gap-5 md:grid-cols-2">
            {/* cv01 */}
            <div class="inview-1 specimen-card flex flex-col justify-between gap-5 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[13px] font-semibold text-[var(--ink)]">
                  {t('glyphs.cv01Title')}
                </span>
                <Switch
                  ariaLabel="Toggle cv01"
                  checked={cv01()}
                  onCheckedChange={setCv01}
                />
              </div>
              <div
                class="py-2 font-mono text-[clamp(1.85rem,3.2vw,2.6rem)] font-medium leading-[1.1] tracking-[0.04em] text-[var(--ink)]"
                style={{ 'font-feature-settings': cv01() ? '"cv01" 1' : '"cv01" 0' }}
              >
                @ $ & % Q
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('glyphs.cv01Desc')}
              </p>
            </div>

            {/* Cursive Italic */}
            <div class="inview-2 specimen-card flex flex-col justify-between gap-5 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[13px] font-semibold text-[var(--ink)]">
                  {t('glyphs.italicTitle')}
                </span>
                <Switch
                  ariaLabel="Toggle italic"
                  checked={italicOn()}
                  onCheckedChange={setItalicOn}
                />
              </div>
              <div
                class={`py-2 font-mono text-[clamp(1.85rem,3.2vw,2.6rem)] font-medium leading-[1.1] text-[var(--accent)] ${
                  italicOn() ? 'italic' : 'not-italic'
                }`}
              >
                flow class
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('glyphs.italicDesc')}
              </p>
            </div>

            {/* cv04 */}
            <div class="inview-3 specimen-card flex flex-col justify-between gap-5 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[13px] font-semibold text-[var(--ink)]">
                  {t('glyphs.cv04Title')}
                </span>
                <Switch
                  ariaLabel="Toggle cv04"
                  checked={cv04()}
                  onCheckedChange={setCv04}
                />
              </div>
              <div
                class="py-2 font-mono text-[clamp(1.85rem,3.2vw,2.6rem)] font-medium leading-[1.1] tracking-[0.06em] text-[var(--ink)]"
                style={{ 'font-feature-settings': cv04() ? '"cv04" 1' : '"cv04" 0' }}
              >
                i l 1 I j
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('glyphs.cv04Desc')}
              </p>
            </div>

            {/* zero */}
            <div class="inview-4 specimen-card flex flex-col justify-between gap-5 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[13px] font-semibold text-[var(--ink)]">
                  {t('glyphs.zeroTitle')}
                </span>
                <Switch
                  ariaLabel="Toggle zero"
                  checked={zeroOn()}
                  onCheckedChange={setZeroOn}
                  tone="sage"
                />
              </div>
              <div
                class="py-2 font-mono text-[clamp(1.85rem,3.2vw,2.6rem)] font-medium leading-[1.1] tracking-[0.04em] text-[var(--ink)]"
                style={{ 'font-feature-settings': zeroOn() ? '"zero" 1' : '"zero" 0' }}
              >
                0 0xO 8070
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('glyphs.zeroDesc')}
              </p>
            </div>
          </div>
        </div>

        {/* Special Ligatures cards (tags, italic connections, smart generic spacing) */}
        <div class="space-y-6 pt-2">
          <h3 class="font-mono text-[17px] font-bold text-[var(--ink)]">
            <TypewriterText text={t('arrows.specialTitle')} speed={TYPEWRITER_SPEED.title} caret />
          </h3>
          <div class="grid grid-cols-1 gap-5 md:grid-cols-3">
            <div class="inview-1 specimen-card flex flex-col justify-between gap-4 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[12px] font-semibold text-[var(--subtle)]">
                  calt
                </span>
                <Switch
                  ariaLabel="Toggle status tags"
                  checked={tagOn()}
                  onCheckedChange={setTagOn}
                />
              </div>
              <div
                class="flex flex-wrap items-center gap-2 font-mono text-[19px] text-[var(--ink)]"
                style={{ 'font-feature-settings': tagOn() ? '"calt" 1' : '"calt" 0' }}
              >
                <span>[TODO]</span>
                <span>[INFO]</span>
                <span>[WARN]</span>
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('arrows.specialTagDesc')}
              </p>
            </div>
            <div class="inview-2 specimen-card flex flex-col justify-between gap-4 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[12px] font-semibold text-[var(--subtle)]">
                  calt
                </span>
                <Switch
                  ariaLabel="Toggle italic connections"
                  checked={connOn()}
                  onCheckedChange={setConnOn}
                />
              </div>
              <div
                class="font-mono text-[18px] italic text-[var(--accent)] sm:text-[19px]"
                style={{ 'font-feature-settings': connOn() ? '"calt" 1' : '"calt" 0' }}
              >
                all class ultra suffix
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('arrows.specialConnDesc')}
              </p>
            </div>
            <div class="inview-3 specimen-card flex flex-col justify-between gap-4 p-6">
              <div class="flex items-center justify-between gap-3">
                <span class="font-mono text-[12px] font-semibold text-[var(--subtle)]">
                  calt
                </span>
                <Switch
                  ariaLabel="Toggle smart generic spacing"
                  checked={gtsOn()}
                  onCheckedChange={setGtsOn}
                  tone="sage"
                />
              </div>
              <div
                class="flex flex-wrap items-center gap-3 font-mono text-[20px]"
                style={{ 'font-feature-settings': gtsOn() ? '"calt" 1' : '"calt" 0' }}
              >
                <span class="relative inline-block whitespace-pre">
                  {/* Unbroken Vec<R<T>> preserves contextual generic spacing */}
                  <span
                    aria-hidden="true"
                    class={`pointer-events-none absolute -inset-y-0.5 left-[7ch] right-0 rounded-[4px] transition-colors ${
                      gtsOn() ? 'bg-[var(--accent-soft)]' : 'bg-transparent'
                    }`}
                  />
                  <span class="relative text-[var(--ink)]">{'Vec<R<T>>'}</span>
                  <span
                    aria-hidden="true"
                    class={`pointer-events-none absolute inset-0 text-[var(--accent)] transition-opacity ${
                      gtsOn() ? 'opacity-100' : 'opacity-0'
                    }`}
                    style={{ 'clip-path': 'inset(0 0 0 7ch)' }}
                  >
                    {'Vec<R<T>>'}
                  </span>
                </span>
                <span class="relative inline-block whitespace-pre">
                  {/* Unbroken 1>>4 run preserves HarfBuzz contextual greater_greater.liga shaping */}
                  <span
                    aria-hidden="true"
                    class={`pointer-events-none absolute -inset-y-0.5 left-[1ch] right-[1ch] rounded-[4px] transition-colors ${
                      gtsOn() ? 'bg-[var(--accent-soft)]' : 'bg-transparent'
                    }`}
                  />
                  <span class="relative text-[var(--ink)]">{'1>>4'}</span>
                  <span
                    aria-hidden="true"
                    class={`pointer-events-none absolute inset-0 text-[var(--accent)] transition-opacity ${
                      gtsOn() ? 'opacity-100' : 'opacity-0'
                    }`}
                    style={{ 'clip-path': 'inset(0 1ch 0 1ch)' }}
                  >
                    {'1>>4'}
                  </span>
                </span>
              </div>
              <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                {t('arrows.specialGtsDesc')}
              </p>
            </div>
          </div>
        </div>

        {/* Pure static Infinite Arrow Ligatures showcase (no top divider line, asymmetric | positions) */}
        <div class="inview-2 space-y-6 pt-4">
          <div class="max-w-[54ch]">
            <h3 class="font-mono text-[17px] font-bold text-[var(--ink)]">
              <TypewriterText text={t('arrows.infiniteTitle')} speed={TYPEWRITER_SPEED.title} caret />
            </h3>
            <p class="mt-2.5 text-[14.5px] font-light leading-[1.7] text-[var(--muted)]">
              <TypewriterText
                text={t('arrows.infiniteCopy')}
                speed={TYPEWRITER_SPEED.copy}
                delay={180}
                caret={false}
              />
            </p>
          </div>

          <div
            class="blueprint-grid overflow-hidden rounded-[16px] border border-[var(--border)] bg-[var(--surface)]/80 px-6 py-8 sm:px-9 sm:py-9"
            style={{
              'font-feature-settings': '"calt" 1, "ss08" 1',
              'font-variant-ligatures': 'contextual',
            }}
          >
            <div class="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-4 font-mono text-[clamp(1.15rem,1.95vw,1.6rem)] leading-[1.35]">
              <For each={STATIC_ARROW_TOKENS}>
                {(arrow) => (
                  <span class={`whitespace-nowrap ${ARROW_TONE_CLASS[arrow.tone ?? 'ink']}`}>
                    {arrow.text}
                  </span>
                )}
              </For>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
