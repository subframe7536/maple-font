import { SegmentedControl as BraceSegmentedControl } from 'brace-ui/segmented-control'
import type { JSX } from '@solidjs/web'
import { For } from 'solid-js'

export interface SegmentedOption<T extends string> {
  value: T
  label: string
  class?: string
  style?: JSX.CSSProperties
}

export interface SegmentedControlProps<T extends string> {
  ariaLabel: string
  value: T
  options: readonly SegmentedOption<T>[]
  onValueChange: (value: T) => void
  class?: string
}

export function SegmentedControl<T extends string>(props: SegmentedControlProps<T>): JSX.Element {
  const colsClass = () => (props.options.length === 2 ? 'grid-cols-2' : 'grid-cols-3')

  return (
    <BraceSegmentedControl.Root
      aria-label={props.ariaLabel}
      value={props.value}
      onValueChange={(next) => {
        if (props.options.some((opt) => opt.value === next)) {
          props.onValueChange(next as T)
        }
      }}
      class={`relative isolate grid rounded-full border border-[var(--pill-track-border)] bg-[var(--pill-track-bg)] p-1 ${colsClass()} ${props.class ?? ''}`}
    >
      <BraceSegmentedControl.Indicator class="pill-segment-indicator" />
      <For each={props.options}>
        {(option) => (
          <BraceSegmentedControl.Item
            value={option.value}
            class={`pill-segment-item ${option.class ?? ''}`}
            style={option.style}
          >
            {option.label}
          </BraceSegmentedControl.Item>
        )}
      </For>
    </BraceSegmentedControl.Root>
  )
}
