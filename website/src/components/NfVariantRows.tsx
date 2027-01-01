import type { JSX } from '@solidjs/web'

import { NERD_FONT_ICON_SAMPLES, type NerdFontIconSample } from '../data/showcase'

export interface NfVariantRow {
  id: 'default' | 'mono' | 'propo'
  label: string
  fontFamily: string
  inlineFontFamily: string
  headingClass: string
  borderClass: string
  barClass: string
  barUnits: (item: NerdFontIconSample) => number
  advanceUnits: (item: NerdFontIconSample) => number
  inviewClass: 'inview-1' | 'inview-2' | 'inview-3'
}

export const NF_INLINE_SAMPLE = '\uf07b src  \ue628 dialog.tsx  \ue0a0 variable  \ue7a8 core'

export const NF_VARIANT_ROWS: readonly NfVariantRow[] = [
  {
    id: 'default',
    label: 'NF (Default)',
    fontFamily: '"Maple Preview NF"',
    inlineFontFamily: '"Maple Preview NF", "Maple Mono VF", monospace',
    headingClass: 'text-accent-alt',
    borderClass: 'border-accent-alt/70',
    barClass: 'bg-accent-alt',
    barUnits: (item) => item.inkWidth,
    advanceUnits: () => 600,
    inviewClass: 'inview-1',
  },
  {
    id: 'mono',
    label: 'NF Mono',
    fontFamily: '"Maple Preview NF Mono"',
    inlineFontFamily: '"Maple Preview NF Mono", "Maple Mono VF", monospace',
    headingClass: 'text-syn-func',
    borderClass: 'border-syn-func/70',
    barClass: 'bg-syn-func',
    barUnits: () => 600,
    advanceUnits: () => 600,
    inviewClass: 'inview-2',
  },
  {
    id: 'propo',
    label: 'NF Propo',
    fontFamily: '"Maple Preview NF Propo"',
    inlineFontFamily: '"Maple Preview NF Propo", "Maple Mono VF", monospace',
    headingClass: 'text-syn-type',
    borderClass: 'border-syn-type/70',
    barClass: 'bg-syn-type',
    barUnits: (item) => item.inkWidth,
    advanceUnits: (item) => item.inkWidth,
    inviewClass: 'inview-3',
  },
]

export function NfVariantSpecimen(props: {
  row: NfVariantRow
  desc: string
  class?: string
}): JSX.Element {
  return (
    <div class={['flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between', props.class]}>
      <div class="min-w-0 space-y-0.5 text-left">
        <h4 class={['m-0 font-mono text-base font-bold tracking-tight', props.row.headingClass]}>
          {props.row.label}
        </h4>
        <p class="m-0 font-mono text-xs text-muted">{props.desc}</p>
      </div>
      <div
        class="overflow-x-auto whitespace-pre rounded-sm bg-bg/70 px-3.5 py-2 font-mono text-[clamp(11px,3.1vw,15px)] leading-snug text-ink"
        style={{
          '--ff': props.row.inlineFontFamily,
          'font-feature-settings': 'normal',
          'font-variation-settings': 'normal',
        }}
      >
        {NF_INLINE_SAMPLE}
      </div>
    </div>
  )
}

export function NfVariantDetails(props: { row: NfVariantRow }): JSX.Element {
  return (
    <div class="grid grid-cols-3 gap-x-4 gap-y-6 border-t border-border pt-5 [--nf-px:clamp(48px,11vw,76px)] md:gap-x-5 lg:grid-cols-6 lg:[--nf-px:62px]">
      {NERD_FONT_ICON_SAMPLES.map((item) => (
        <figure class="m-0 space-y-2">
          <div class="relative flex h-[calc(var(--nf-px)+18px)] w-full items-end justify-start border-b border-border-strong">
            <div
              class={[
                'absolute bottom-0 left-0 flex h-[calc(var(--nf-px)+10px)] items-end justify-start border-x border-dashed',
                props.row.borderClass,
              ]}
            >
              <span
                aria-hidden="true"
                class="relative z-10 inline-block leading-none text-ink select-none"
                style={{
                  '--ff': props.row.fontFamily,
                  'font-size': 'var(--nf-px)',
                  'font-feature-settings': 'normal',
                  'font-variation-settings': 'normal',
                }}
              >
                {item.glyph}
              </span>
            </div>
          </div>

          <div
            class="relative h-1.5 border-t border-border-strong"
            style={{ width: 'var(--nf-px)' }}
          >
            <span
              aria-hidden="true"
              class={['block h-1 rounded-full', props.row.barClass]}
              style={{
                width: `calc(${props.row.barUnits(item) / 1000} * var(--nf-px))`,
                'margin-top': '-2px',
              }}
            />
          </div>

          <figcaption class="space-y-0.5 font-mono leading-snug">
            <div class="truncate text-xs text-subtle">{item.name}</div>
            <div class="text-xs tabular-nums text-ink">
              {props.row.advanceUnits(item)} <span class="text-muted">u</span>
            </div>
          </figcaption>
        </figure>
      ))}
    </div>
  )
}
