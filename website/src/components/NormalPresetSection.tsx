import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import { NORMAL_PRESET_FEATURES } from '../data/features'
import { buildPlaygroundPath, useI18n } from '../i18n'
import { withBase } from '../lib/base-path'
import { TYPEWRITER_SPEED, TypewriterText } from './TypewriterText'
import { SectionHeader } from './ui'

const NORMAL_SETTINGS = `"calt" 1, ${NORMAL_PRESET_FEATURES.map((id) => `"${id}" 1`).join(', ')}`

interface DiffSegment {
  text: string
  italic?: boolean
  changed?: boolean
}

// Structured lines mirroring resources/preview-normal.webp so italic keywords
// showcase the actual cv33-cv36 + ss06 cursive differences alongside cv01/cv02/cv61/cv62/cv69.
const PRESET_LINES: readonly (readonly DiffSegment[])[] = [
  [
    { text: 'cl', italic: true, changed: true },
    { text: 'ass', italic: true },
    { text: ' Test {' },
  ],
  [
    { text: '  pr', italic: true },
    { text: 'i', italic: true, changed: true },
    { text: 'v', italic: true },
    { text: 'a', italic: true, changed: true },
    { text: 'te', italic: true },
    { text: ' n' },
    { text: 'a', changed: true },
    { text: 'me: str' },
    { text: 'i', italic: false },
    { text: 'ng' },
    { text: ';', changed: true },
  ],
  [],
  [
    { text: '  ' },
    { text: '@', changed: true },
    { text: 'Log' },
  ],
  [
    { text: '  pub', italic: true },
    { text: 'li', italic: true, changed: true },
    { text: 'c', italic: true },
    { text: ' query(): void {' },
  ],
  [
    { text: '    console.log(`Hello' },
    { text: ',', changed: true },
    { text: ' ' },
    { text: '$', changed: true },
    { text: '{' },
    { text: 'th', italic: true },
    { text: 'i', italic: true, changed: true },
    { text: 's', italic: true },
    { text: '.n' },
    { text: 'a', changed: true },
    { text: 'me} ' },
    { text: '-->', changed: true },
    { text: '`);' },
  ],
  [{ text: '  }' }],
  [{ text: '}' }],
]

function PresetDiffCode(props: { variant: 'default' | 'normal'; featureSettings: string }): JSX.Element {
  const highlightClass = () =>
    props.variant === 'default'
      ? 'rounded-[3px] bg-[var(--diff-default-bg)] text-[var(--diff-default-ink)]'
      : 'rounded-[3px] bg-[var(--diff-normal-bg)] text-[var(--diff-normal-ink)]'

  return (
    <pre
      class="maple-editor-code m-0 overflow-x-auto bg-transparent p-0 font-mono text-[15px] leading-[1.85] sm:text-[16px]"
      style={{ 'font-feature-settings': props.featureSettings }}
    >
      <code style={{ 'font-feature-settings': props.featureSettings }}>
        <For each={PRESET_LINES}>
          {(line) => (
            <div class="min-h-[1.6em] whitespace-pre">
              <For each={line}>
                {(seg) => (
                  <span
                    class={`${seg.italic ? 'italic' : ''} ${
                      seg.changed ? highlightClass() : 'text-[var(--muted)]'
                    }`}
                  >
                    {seg.text}
                  </span>
                )}
              </For>
            </div>
          )}
        </For>
      </code>
    </pre>
  )
}

export function NormalPresetSection(): JSX.Element {
  const { locale, t } = useI18n()
  const [copiedPrompt, setCopiedPrompt] = createSignal(false)

  const handleCopyPrompt = async () => {
    const origin = typeof window === 'undefined' ? '' : window.location.origin
    const url = `${origin}${withBase('/custom.md')}`
    const prompt = t('preset.aiPromptTemplate').replace('{url}', url)
    try {
      await navigator.clipboard.writeText(prompt)
      setCopiedPrompt(true)
      window.setTimeout(() => setCopiedPrompt(false), 1800)
    } catch {
      // Clipboard API may be unavailable on non-secure origins.
    }
  }

  return (
    <section id="presets" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell grid grid-cols-1 items-start gap-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:gap-16">
        <div>
          <SectionHeader
            eyebrow={t('preset.eyebrow')}
            title={t('preset.title')}
            copy={t('preset.copy')}
          />

          {/* Highlight prebuilt Maple Mono Normal availability */}
          <div class="inview-1 mt-6 rounded-[12px] border border-[var(--sage)]/45 bg-[var(--diff-normal-bg)] px-4 py-3 font-mono text-[12px] leading-[1.6] text-[var(--diff-normal-ink)]">
            <TypewriterText text={t('preset.prebuiltNote')} speed={TYPEWRITER_SPEED.copy} delay={320} caret={false} />
          </div>

          <div class="inview-2 mt-6 space-y-4">
            <div class="rounded-[12px] border border-[var(--border)] bg-[var(--surface)]/80 p-4 space-y-3">
              <div class="space-y-1">
                <p class="font-mono text-[12.5px] font-semibold text-[var(--ink)]">
                  {t('preset.aiGuideTitle')}
                </p>
                <p class="font-mono text-[12px] font-light leading-[1.65] text-[var(--muted)]">
                  {t('preset.aiGuideDesc')}
                </p>
              </div>
              <div class="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={handleCopyPrompt}
                  class="pill-secondary h-8 cursor-pointer px-3.5 text-[11.5px]"
                >
                  <span
                    class={
                      copiedPrompt()
                        ? 'i-lucide-check text-[13px] text-[var(--sage)]'
                        : 'i-lucide-copy text-[13px]'
                    }
                  />
                  <span>{copiedPrompt() ? t('preset.copiedPrompt') : t('preset.copyPrompt')}</span>
                </button>
                <a
                  href={withBase('/custom.md')}
                  target="_blank"
                  rel="noreferrer"
                  class="font-mono text-[11.5px] text-[var(--subtle)] underline decoration-[var(--border-strong)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
                >
                  /custom.md
                </a>
              </div>
            </div>

            <a href={buildPlaygroundPath(locale())} class="pill-secondary h-9 px-4 text-[12px]">
              <span>{t('preset.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-[13px]" />
            </a>
          </div>
        </div>

        {/* Vertical stacked comparison cards with exact Default vs Normal OpenType settings */}
        <div class="flex flex-col gap-5">
          <div class="inview-1 rounded-[16px] border border-[var(--border)] bg-[var(--surface)]/80 p-6 sm:p-7">
            <div class="mb-4 flex items-center justify-between gap-2 border-b border-[var(--border)]/70 pb-3">
              <span class="font-mono text-[13px] font-semibold text-[var(--ink)]">
                {t('preset.defaultLabel')}
              </span>
              <span class="rounded-full bg-[var(--diff-default-bg)] px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--diff-default-ink)]">
                {t('preset.defaultBadge')}
              </span>
            </div>
            <PresetDiffCode variant="default" featureSettings='"calt" 1' />
          </div>

          <div class="inview-2 rounded-[16px] border border-[var(--border)] bg-[var(--surface)]/80 p-6 sm:p-7">
            <div class="mb-4 flex items-center justify-between gap-2 border-b border-[var(--border)]/70 pb-3">
              <span class="font-mono text-[13px] font-semibold text-[var(--ink)]">
                {t('preset.normalLabel')}
              </span>
              <span class="rounded-full bg-[var(--diff-normal-bg)] px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--diff-normal-ink)]">
                {t('preset.normalBadge')}
              </span>
            </div>
            <PresetDiffCode variant="normal" featureSettings={NORMAL_SETTINGS} />
          </div>
        </div>
      </div>
    </section>
  )
}
