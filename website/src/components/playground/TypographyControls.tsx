import type { JSX } from '@solidjs/web'

import { type FontWidth, widthFontFamily } from '../../data/features'
import { useI18n } from '../../i18n'
import { SegmentedControl, Slider } from '../ui'

export interface TypographyControlsProps {
  weight: number
  setWeight: (value: number) => void
  fontSize: number
  setFontSize: (value: number) => void
  lineHeight: number
  setLineHeight: (value: number) => void
  width: FontWidth
  setWidth: (value: FontWidth) => void
  italic: boolean
  setItalic: (value: boolean) => void
}

export function TypographyControlsContent(props: TypographyControlsProps): JSX.Element {
  const { t } = useI18n()

  return (
    <div class="flex w-full flex-col gap-3.5">
      <div class="flex w-full flex-wrap items-center gap-x-6 gap-y-3">
        <div class="flex min-w-[180px] flex-1 items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
            {t('specimen.weight')}
          </span>
          <Slider
            min={100}
            max={800}
            step={10}
            value={props.weight}
            onValueChange={props.setWeight}
            tone="accent"
            ariaLabel={t('specimen.weight')}
            class="min-w-[100px] flex-1"
          />
          <span class="w-8 shrink-0 font-mono text-xs font-semibold tabular-nums text-ink">
            {props.weight}
          </span>
        </div>

        <div class="flex min-w-[180px] flex-1 items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
            {t('playground.size')}
          </span>
          <Slider
            min={12}
            max={28}
            step={1}
            value={props.fontSize}
            onValueChange={props.setFontSize}
            ariaLabel={t('playground.size')}
            class="min-w-[100px] flex-1"
          />
          <span class="w-9 shrink-0 font-mono text-xs font-semibold tabular-nums text-ink">
            {props.fontSize}px
          </span>
        </div>

        <div class="flex min-w-[180px] flex-1 items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
            {t('playground.lineHeight')}
          </span>
          <Slider
            min={1.2}
            max={2.2}
            step={0.1}
            value={props.lineHeight}
            onValueChange={props.setLineHeight}
            ariaLabel={t('playground.lineHeight')}
            class="min-w-[100px] flex-1"
          />
          <span class="w-7 shrink-0 font-mono text-xs font-semibold tabular-nums text-ink">
            {props.lineHeight.toFixed(1)}
          </span>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-x-6 gap-y-2.5">
        <div class="flex items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
            {t('playground.width')}
          </span>
          <SegmentedControl<FontWidth>
            ariaLabel={t('playground.width')}
            value={props.width}
            onValueChange={props.setWidth}
            options={[
              {
                value: 'default',
                label: t('specimen.widthDefault'),
                style: { '--ff': widthFontFamily('default') },
              },
              {
                value: 'narrow',
                label: t('specimen.widthNarrow'),
                style: { '--ff': widthFontFamily('narrow') },
              },
              {
                value: 'slim',
                label: t('specimen.widthSlim'),
                style: { '--ff': widthFontFamily('slim') },
              },
            ]}
            class="w-52"
          />
        </div>

        <div class="flex items-center gap-2.5">
          <span class="shrink-0 font-mono text-xs text-muted">
            {t('playground.italic')}
          </span>
          <SegmentedControl<'normal' | 'italic'>
            ariaLabel={t('playground.italic')}
            value={props.italic ? 'italic' : 'normal'}
            onValueChange={(val) => props.setItalic(val === 'italic')}
            options={[
              { value: 'normal', label: t('playground.styleRegular'), class: 'not-italic' },
              { value: 'italic', label: t('playground.styleItalic'), class: 'italic' },
            ]}
            class="w-36"
          />
        </div>
      </div>
    </div>
  )
}
