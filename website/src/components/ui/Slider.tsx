import { Slider as BraceSlider } from 'brace-ui/slider'
import type { JSX } from '@solidjs/web'

export interface SliderProps {
  min: number
  max: number
  step?: number
  value: number
  onValueChange: (value: number) => void
  tone?: 'accent' | 'ink'
  ariaLabel?: string
  class?: string
}

export function Slider(props: SliderProps): JSX.Element {
  const tone = () => props.tone ?? 'accent'
  const indicatorClass = () => (tone() === 'ink' ? 'bg-[var(--ink)]' : 'bg-[var(--accent)]')
  const thumbBorderClass = () =>
    tone() === 'ink' ? 'border-[var(--ink)]' : 'border-[var(--accent)]'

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
          <BraceSlider.Indicator class={`rounded-full ${indicatorClass()}`} />
          <BraceSlider.Thumb
            aria-label={props.ariaLabel}
            class={`size-3.5 cursor-grab rounded-full border bg-[var(--surface-elevated)] shadow-sm active:cursor-grabbing focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2) ${thumbBorderClass()}`}
          />
        </BraceSlider.Track>
      </BraceSlider.Control>
    </BraceSlider.Root>
  )
}
