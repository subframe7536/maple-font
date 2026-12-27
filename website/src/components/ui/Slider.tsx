import { Slider as BraceSlider } from 'brace-ui/slider'
import type { JSX } from '@solidjs/web'

export interface SliderProps {
  min: number
  max: number
  step?: number
  value: number
  onValueChange: (value: number) => void
  ariaLabel?: string
  class?: string
}

export function Slider(props: SliderProps): JSX.Element {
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
        <BraceSlider.Track class="relative h-[2px] w-full rounded-full bg-[var(--border-strong)]">
          <BraceSlider.Indicator class="rounded-full bg-[var(--accent)]" />
          <BraceSlider.Thumb
            aria-label={props.ariaLabel}
            class="size-3.5 cursor-grab rounded-full border border-[var(--accent)] bg-[var(--surface-elevated)] shadow-sm active:cursor-grabbing focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2)"
          />
        </BraceSlider.Track>
      </BraceSlider.Control>
    </BraceSlider.Root>
  )
}
