import type { JSX } from '@solidjs/web'
import { For } from 'solid-js'

import { useI18n } from '../i18n'
import { SectionHeader } from './ui'

interface RichSegment {
  kind: 'plain' | 'bold' | 'underline'
  text: string
}

const RICH_TOKEN_RE = /(\*\*[^*]+\*\*|__[^_]+__)/g

function parseRichText(input: string): RichSegment[] {
  const segments: RichSegment[] = []
  let lastIndex = 0
  RICH_TOKEN_RE.lastIndex = 0
  let match: RegExpExecArray | null

  while ((match = RICH_TOKEN_RE.exec(input)) !== null) {
    if (match.index > lastIndex) {
      segments.push({ kind: 'plain', text: input.slice(lastIndex, match.index) })
    }
    const raw = match[0]
    if (raw.startsWith('**')) {
      segments.push({ kind: 'bold', text: raw.slice(2, -2) })
    } else {
      segments.push({ kind: 'underline', text: raw.slice(2, -2) })
    }
    lastIndex = match.index + raw.length
  }

  if (lastIndex < input.length) {
    segments.push({ kind: 'plain', text: input.slice(lastIndex) })
  }
  return segments
}

function RichText(props: { text: string; italicUnderline?: boolean }): JSX.Element {
  return (
    <For each={parseRichText(props.text)}>
      {(seg) => {
        if (seg.kind === 'bold') {
          return <strong class="font-bold text-[var(--ink)]">{seg.text}</strong>
        }
        if (seg.kind === 'underline') {
          const isItalic = props.italicUnderline && /^[\x20-\x7e]+$/.test(seg.text)
          return (
            <span
              class={`underline decoration-[var(--accent)] decoration-1.5 underline-offset-4 text-[var(--ink)] ${
                isItalic ? 'italic' : ''
              }`}
            >
              {seg.text}
            </span>
          )
        }
        return <>{seg.text}</>
      }}
    </For>
  )
}

export function WhySection(): JSX.Element {
  const { t } = useI18n()

  const points = () => [
    { index: '1', label: 'JetBrains Mono', text: t('why.pointJbm') },
    { index: '2', label: 'Fira Code', text: t('why.pointFira') },
    { index: '3', label: 'Victor Mono', text: t('why.pointVictor') },
    { index: '4', label: 'Sarasa Gothic', text: t('why.pointSarasa') },
    { index: '5', label: 'Rounded', text: t('why.pointRound'), accent: true },
    { index: '6', label: 'NF + CJK', text: t('why.pointPriority'), accent: true },
  ]

  return (
    <section id="why" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-12">
        <SectionHeader
          eyebrow={t('why.eyebrow')}
          title={t('why.title')}
          copy={t('why.lead')}
          class="max-w-[60ch]"
          copyClass="max-w-[58ch]"
        />

        <div class="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <For each={points()}>
            {(item, idx) => (
              <div
                class={`${
                  (['inview-1', 'inview-2', 'inview-3', 'inview-4', 'inview-5', 'inview-6'] as const)[
                    idx()
                  ] ?? 'inview-1'
                } specimen-card relative flex flex-col gap-3 overflow-hidden p-6 ${
                  item.accent ? 'border-[var(--sage)]/45 bg-[var(--sage-soft)]/35' : ''
                }`}
              >
                <span
                  aria-hidden="true"
                  class={`pointer-events-none absolute -right-1 -bottom-5 select-none font-mono text-[108px] font-bold italic leading-none tabular-nums ${
                    item.accent ? 'text-[var(--sage)]/12' : 'text-[var(--ink)]/6'
                  }`}
                >
                  {item.index}
                </span>
                <span
                  class={`relative z-10 font-mono text-[17px] font-bold tracking-[-0.02em] sm:text-[18px] ${
                    item.accent ? 'text-[var(--sage)]' : 'text-[var(--accent)]'
                  }`}
                >
                  {item.label}
                </span>
                <p class="relative z-10 m-0 font-mono text-[13.5px] font-light leading-[1.72] text-[var(--muted)]">
                  <RichText text={item.text} />
                </p>
              </div>
            )}
          </For>
        </div>

        <p class="inview-2 rounded-[12px] border border-[var(--sage)]/40 bg-[var(--sage-soft)] px-7 py-6 font-mono text-[16px] font-light leading-[1.78] text-[var(--ink)] sm:text-[17.5px]">
          <RichText text={t('why.conclusion')} italicUnderline />
        </p>
      </div>
    </section>
  )
}
