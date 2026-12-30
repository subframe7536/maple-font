import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import { type ArrowToken, INFINITE_ARROW_TOKENS } from '../data/showcase'
import { useI18n } from '../i18n'
import { TYPEWRITER_SPEED, TypewriterText } from './TypewriterText'
import { PillTab, PillTabsList, SectionHeader, Switch, TabsRoot, Tooltip, TooltipContent, TooltipTrigger } from './ui'

const GENERIC_LIGATURE_ROWS: readonly (readonly string[])[] = [
  ['<>', '??', '!==', '...', '|->'],
  ['<!--', '++', '!!', '~>', '</>'],
  ['<=', '###', ':=', '<==>', '|>'],
]

const ARROW_TONE_CLASS: Record<NonNullable<ArrowToken['tone']>, string> = {
  ink: 'text-ink',
  muted: 'text-muted',
  accent: 'text-accent-ink',
  'accent-alt': 'text-accent-alt',
}

export function ArrowsSection(): JSX.Element {
  const { t } = useI18n()
  const [calt, setCalt] = createSignal<'1' | '0'>('1')
  const [tagOn, setTagOn] = createSignal(true)
  const [connOn, setConnOn] = createSignal(true)
  const connectionClass = () => [
    'rounded-xs transition-colors',
    { 'bg-accent-soft text-accent-ink': connOn() },
  ]
  const [gtsOn, setGtsOn] = createSignal(true)

  return (
    <section id="arrows" class="editorial-section">
      <div class="section-shell space-y-8">
        <SectionHeader
          eyebrow={t('arrows.eyebrow')}
          title={t('arrows.title')}
          dotTone="accent-alt"
        />

        {/* Signature giant ligature display */}
        <div class="inview-1 ligature-container text-rail space-y-6">
          <TabsRoot
            value={calt()}
            onValueChange={(val) => {
              if (val === '1' || val === '0') {
                setCalt(val)
              }
            }}
            class="w-fit"
          >
            <PillTabsList>
              <PillTab value="1" class="px-4 py-1.5 text-xs">
                {t('arrows.ligatureOn')}
              </PillTab>
              <PillTab value="0" class="px-4 py-1.5 text-xs">
                {t('arrows.ligatureOff')}
              </PillTab>
            </PillTabsList>
          </TabsRoot>

          <div
            class="ligature-display flex flex-col gap-4 overflow-hidden font-mono leading-tight text-subtle/55 transition-colors duration-250"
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
                                ? 'text-accent-ink transition-colors duration-250'
                                : 'text-ink/70 transition-colors duration-250'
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

        {/* Special Ligatures cards (tags, italic connections, smart generic spacing) */}
        <div class="space-y-6 pt-2">
          <h3 class="text-rail font-mono text-lg font-bold text-ink">
            <TypewriterText text={t('arrows.specialTitle')} speed={TYPEWRITER_SPEED.title} caret />
          </h3>
          <div class="grid grid-cols-1 gap-5 sm:gap-6 md:grid-cols-3">
            <div class="inview-1 specimen-card card-px card-py flex flex-col justify-between gap-4">
              <div class="flex items-center justify-between gap-3">
                <Tooltip>
                  <TooltipTrigger
                    type="button"
                    class="cursor-help font-mono text-xs font-semibold text-ink underline decoration-dotted decoration-border-strong underline-offset-4"
                  >
                    {t('arrows.specialTagTitle')}
                  </TooltipTrigger>
                  <TooltipContent>
                    {t('arrows.specialTagDesc')} (calt)
                  </TooltipContent>
                </Tooltip>
                <Switch
                  ariaLabel={t('arrows.specialTagTitle')}
                  checked={tagOn()}
                  onCheckedChange={setTagOn}
                />
              </div>
              <div
                class="flex flex-wrap items-center gap-2 font-mono text-xl text-ink"
                style={{ 'font-feature-settings': tagOn() ? '"calt" 1' : '"calt" 0' }}
              >
                <span>[TODO]</span>
                <span>[INFO]</span>
                <span>[WARN]</span>
              </div>
            </div>
            <div class="inview-2 specimen-card card-px card-py flex flex-col justify-between gap-4">
              <div class="flex items-center justify-between gap-3">
                <Tooltip>
                  <TooltipTrigger
                    type="button"
                    class="cursor-help font-mono text-xs font-semibold text-ink underline decoration-dotted decoration-border-strong underline-offset-4"
                  >
                    {t('arrows.specialConnTitle')}
                  </TooltipTrigger>
                  <TooltipContent>
                    {t('arrows.specialConnDesc')} (calt)
                  </TooltipContent>
                </Tooltip>
                <Switch
                  ariaLabel={t('arrows.specialConnTitle')}
                  checked={connOn()}
                  onCheckedChange={setConnOn}
                />
              </div>
              <div
                class="font-mono text-lg italic text-ink sm:text-xl"
                style={{ 'font-feature-settings': connOn() ? '"calt" 1' : '"calt" 0' }}
              >
                <span class={connectionClass()}>all</span>{' '}
                <span class={connectionClass()}>cl</span>ass{' '}
                <span class={connectionClass()}>ul</span>tra{' '}
                su<span class={connectionClass()}>ff</span>ix
              </div>
            </div>
            <div class="inview-3 specimen-card card-px card-py flex flex-col justify-between gap-4">
              <div class="flex items-center justify-between gap-3">
                <Tooltip>
                  <TooltipTrigger
                    type="button"
                    class="cursor-help font-mono text-xs font-semibold text-ink underline decoration-dotted decoration-border-strong underline-offset-4"
                  >
                    {t('arrows.specialGtsTitle')}
                  </TooltipTrigger>
                  <TooltipContent>
                    {t('arrows.specialGtsDesc')} (calt)
                  </TooltipContent>
                </Tooltip>
                <Switch
                  ariaLabel={t('arrows.specialGtsTitle')}
                  checked={gtsOn()}
                  onCheckedChange={setGtsOn}
                  tone="accent-alt"
                />
              </div>
              <div
                class="flex flex-wrap items-center gap-3 font-mono text-xl"
                style={{ 'font-feature-settings': gtsOn() ? '"calt" 1' : '"calt" 0' }}
              >
                <span class="relative inline-block whitespace-pre">
                  {/* Unbroken Vec<R<T>> preserves contextual generic spacing */}
                  <span
                    aria-hidden="true"
                    class={[
                      'pointer-events-none absolute -inset-y-0.5 left-[7ch] right-0 rounded-xs transition-colors',
                      gtsOn() ? 'bg-accent-soft' : 'bg-transparent',
                    ]}
                  />
                  <span class="relative text-ink">{'Vec<R<T>>'}</span>
                  <span
                    aria-hidden="true"
                    class={[
                      'pointer-events-none absolute inset-0 text-accent-ink transition-opacity',
                      gtsOn() ? 'opacity-100' : 'opacity-0',
                    ]}
                    style={{ 'clip-path': 'inset(0 0 0 7ch)' }}
                  >
                    {'Vec<R<T>>'}
                  </span>
                </span>
                <span class="relative inline-block whitespace-pre">
                  {/* Unbroken 1>>4 run preserves HarfBuzz contextual greater_greater.liga shaping */}
                  <span
                    aria-hidden="true"
                    class={[
                      'pointer-events-none absolute -inset-y-0.5 left-[1ch] right-[1ch] rounded-xs transition-colors',
                      gtsOn() ? 'bg-accent-soft' : 'bg-transparent',
                    ]}
                  />
                  <span class="relative text-ink">{'1>>4'}</span>
                  <span
                    aria-hidden="true"
                    class={[
                      'pointer-events-none absolute inset-0 text-accent-ink transition-opacity',
                      gtsOn() ? 'opacity-100' : 'opacity-0',
                    ]}
                    style={{ 'clip-path': 'inset(0 1ch 0 1ch)' }}
                  >
                    {'1>>4'}
                  </span>
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Pure static Infinite Arrow Ligatures showcase */}
        <div class="inview-2 space-y-4 pt-2">
          <h3 class="text-rail font-mono text-lg font-bold text-ink">
            <TypewriterText text={t('arrows.infiniteTitle')} speed={TYPEWRITER_SPEED.title} caret />
          </h3>

          <div
            class="card-px overflow-hidden rounded-lg border border-border bg-surface/80 py-5 sm:py-8"
            style={{
              'font-feature-settings': '"calt" 1, "ss08" 1',
              'font-variant-ligatures': 'contextual',
            }}
          >
            <div class="flex flex-wrap items-baseline justify-center gap-x-4 gap-y-3 font-mono text-[clamp(1rem,1.9vw,1.55rem)] leading-snug sm:justify-between sm:gap-x-5 sm:gap-y-4">
              <For each={INFINITE_ARROW_TOKENS}>
                {(arrow) => (
                  <span class={['whitespace-nowrap', ARROW_TONE_CLASS[arrow.tone ?? 'ink']]}>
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
