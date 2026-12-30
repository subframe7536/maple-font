import type { JSX } from '@solidjs/web'
import { For, createMemo } from 'solid-js'

import { useI18n } from '../../i18n'
import type { UnifiedFontConfig } from '../../lib/font-config'

export interface ChooseReceiptCardProps {
  config: UnifiedFontConfig
  familyName: string
  previewFontFamily: string
  featureSettings: string
  styleLabel: string
  widthLabel: string
  widthUnits: number
  ligatureLabel: string
  languageLabel: string
  iconsLabel: string
  formatLabel: string
  sizeLabel: string | null
  releaseTag: string
  downloadable: boolean
}

const MATRIX_ROWS: readonly (readonly string[])[] = [
  ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'],
  ['I', 'J', 'K', 'L', 'M', 'N', 'O', 'P'],
  ['Q', 'R', 'S', 'T', 'U', 'V', 'W', 'X'],
  ['Y', 'Z', 'a', 'b', 'c', 'd', 'e', 'f'],
  ['g', 'h', 'i', 'j', 'k', 'l', 'm', 'n'],
  ['o', 'p', 'q', 'r', 's', 't', 'u', 'v'],
  ['w', 'x', 'y', 'z', '0', '1', '2', '3'],
  ['4', '5', '6', '7', '8', '9', '@', '&'],
  [':', ';', '!', '?', ',', '.', '"', "'"],
  ['[', ']', '{', '}', '(', ')', '#', '%'],
  ['*', '+', '-', '=', '<', '>', '/', '\\'],
  ['_', '|', '~', '^', '$', '`', '→', '≠'],
]

interface BarcodeBar {
  x: number
  w: number
}

function buildBarcodeBars(seed: string): BarcodeBar[] {
  let state = 0x9e3779b9
  for (let i = 0; i < seed.length; i += 1) {
    state = Math.imul(state ^ seed.charCodeAt(i), 0x85ebca6b)
  }
  const bars: BarcodeBar[] = []
  let x = 0
  // Guard start bars
  bars.push({ x, w: 2 })
  x += 4
  bars.push({ x, w: 2 })
  x += 5

  for (let i = 0; i < 48; i += 1) {
    state = Math.imul(state ^ (state >>> 13), 0xc2b2ae35) >>> 0
    const width = (state & 3) === 0 ? 4 : (state & 1) === 0 ? 2 : 1
    const gap = ((state >>> 4) & 3) === 0 ? 4 : ((state >>> 4) & 1) === 0 ? 2 : 3
    bars.push({ x, w: width })
    x += width + gap
  }

  // Guard end bars
  bars.push({ x, w: 2 })
  x += 4
  bars.push({ x, w: 2 })
  return bars
}

export function ChooseReceiptCard(props: ChooseReceiptCardProps): JSX.Element {
  const { t } = useI18n()

  const seed = createMemo(() =>
    [
      props.familyName,
      props.config.selection.style,
      props.config.selection.width,
      props.config.selection.cjk,
      props.config.selection.nerdFont,
      props.config.selection.ligature ? '1' : '0',
      props.config.build.format,
      props.config.build.hinted ? '1' : '0',
      props.releaseTag,
    ].join('|'),
  )

  const barcode = createMemo(() => {
    const bars = buildBarcodeBars(seed())
    const last = bars[bars.length - 1]
    const totalWidth = last ? last.x + last.w : 240
    return { bars, totalWidth }
  })

  const specimenRows = createMemo(() => {
    const rows = MATRIX_ROWS.map((r) => [...r])
    const cjk = props.config.selection.cjk
    if (cjk === 'cn') {
      rows[rows.length - 1] = ['永', '字', '码', '风', '格', '→', '≠', '≡']
    } else if (cjk === 'tc') {
      rows[rows.length - 1] = ['永', '字', '碼', '風', '格', '→', '≠', '≡']
    } else if (cjk === 'jp') {
      rows[rows.length - 1] = ['あ', 'い', '漢', '字', '幅', '→', '≠', '≡']
    } else if (cjk === 'kr') {
      rows[rows.length - 1] = ['한', '글', '코', '드', '폭', '→', '≠', '≡']
    }
    return rows
  })

  const receiptLines = createMemo(() => [
    { label: t('choose.stepStyle'), value: props.styleLabel },
    { label: t('choose.stepWidth'), value: `${props.widthLabel} (${props.widthUnits}u)` },
    { label: t('choose.ligatureStateLabel'), value: props.ligatureLabel },
    { label: t('choose.stepLanguage'), value: props.languageLabel },
    { label: t('choose.stepIcons'), value: props.iconsLabel },
    { label: t('playground.format'), value: props.formatLabel },
  ])

  const totalText = () => (props.downloadable && props.sizeLabel ? props.sizeLabel : 'Custom')

  return (
    <div
      data-active=""
      class="choose-guide-panel specimen-card relative flex h-full min-h-[420px] flex-col overflow-hidden border-border bg-surface lg:min-h-0"
    >
      {/* Full-bleed live glyph matrix rendered with the user's configured font */}
      <div
        aria-hidden="true"
        class="pointer-events-none absolute inset-0 flex select-none flex-col justify-between px-6 py-5 sm:px-8 sm:py-6"
        style={{
          '--ff': props.previewFontFamily,
          'font-feature-settings': props.featureSettings,
          'font-variation-settings': `"wght" ${props.config.preview.weight}`,
        }}
      >
        <For each={specimenRows()}>
          {(row, rowIdx) => (
            <div
              class="grid grid-cols-8 items-center justify-items-center text-[clamp(1.15rem,2.15vw,1.95rem)] leading-none text-ink/20"
              style={{
                'font-weight': String(300 + (rowIdx() % 4) * 140),
                'font-style': props.config.preview.italic && rowIdx() >= 3 && rowIdx() <= 5 ? 'italic' : 'normal',
              }}
            >
              <For each={row}>
                {(ch) => <span>{ch}</span>}
              </For>
            </div>
          )}
        </For>
      </div>

      {/* Floating translucent specimen receipt card (neutral ink/paper contrast keeps primary CTA dominant) */}
      <div class="relative z-10 mt-auto flex w-full justify-end p-4 sm:p-6">
        <div class="w-full max-w-[400px] space-y-4 rounded-lg border border-bg/15 bg-ink/92 p-5 text-bg shadow-dialog backdrop-blur-md sm:p-6">
          <div class="flex items-baseline justify-between gap-3">
            <span class="truncate font-mono text-base font-bold tracking-tight">
              {props.familyName}
            </span>
            <span class="shrink-0 font-mono text-xs tabular-nums opacity-70">
              {props.releaseTag}
            </span>
          </div>

          <dl class="m-0 space-y-1.5 font-mono text-xs">
            <For each={receiptLines()}>
              {(row) => (
                <div class="flex items-baseline justify-between gap-3">
                  <dt class="shrink-0 opacity-65">{row.label}</dt>
                  <dd class="m-0 truncate text-right font-semibold tabular-nums">
                    {row.value}
                  </dd>
                </div>
              )}
            </For>
          </dl>

          <div class="border-t border-dashed border-bg/25 pt-3.5">
            <div class="flex items-baseline justify-between gap-3">
              <span class="font-mono text-sm font-medium opacity-75">Total</span>
              <span class="font-mono text-[clamp(1.75rem,3vw,2.4rem)] font-bold leading-none tracking-tight tabular-nums">
                {totalText()}
              </span>
            </div>

            <div class="mt-4 overflow-hidden rounded-xs bg-bg px-3 py-2 text-ink">
              <svg
                aria-hidden="true"
                viewBox={`0 0 ${barcode().totalWidth} 36`}
                preserveAspectRatio="none"
                class="block h-9 w-full"
              >
                <For each={barcode().bars}>
                  {(bar) => (
                    <rect
                      x={bar.x}
                      y={0}
                      width={bar.w}
                      height={36}
                      fill="currentColor"
                    />
                  )}
                </For>
              </svg>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
