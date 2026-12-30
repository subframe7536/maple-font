import { Slider as BraceSlider } from 'brace-ui/slider'
import type { JSX } from '@solidjs/web'

export interface SliderProps {
  min: number
  max: number
  step?: number
  value: number
  onValueChange: (value: number) => void
  tone?: 'accent' | 'accent-alt'
  ariaLabel?: string
  class?: string
}

const INDICATOR_CLASS: Record<NonNullable<SliderProps['tone']>, string> = {
  accent: 'rounded-full bg-accent',
  'accent-alt': 'rounded-full bg-accent-alt',
}

const THUMB_CLASS: Record<NonNullable<SliderProps['tone']>, string> = {
  accent:
    'size-3.5 cursor-grab rounded-full border border-accent bg-surface-elevated shadow-sm active:cursor-grabbing focus-visible:(outline-2 outline-accent outline-offset-2)',
  'accent-alt':
    'size-3.5 cursor-grab rounded-full border border-accent-alt bg-surface-elevated shadow-sm active:cursor-grabbing focus-visible:(outline-2 outline-accent-alt outline-offset-2)',
}

export function Slider(props: SliderProps): JSX.Element {
  const tone = () => props.tone ?? 'accent-alt'

  return (
    <BraceSlider.Root
      min={props.min}
      max={props.max}
      step={props.step ?? 1}
      value={props.value}
      onValueChange={(next) => {
        const resolved = typeof next === 'number' ? next : (next[0] ?? props.value)
        props.onValueChange(resolved)
      }}
      class={props.class}
    >
      <BraceSlider.Control class="flex touch-none items-center py-2 select-none">
        <BraceSlider.Track class="relative h-[2px] w-full rounded-full bg-border-strong">
          <BraceSlider.Indicator class={INDICATOR_CLASS[tone()]} />
          <BraceSlider.Thumb
            aria-label={props.ariaLabel}
            class={THUMB_CLASS[tone()]}
          />
        </BraceSlider.Track>
      </BraceSlider.Control>
    </BraceSlider.Root>
  )
}
