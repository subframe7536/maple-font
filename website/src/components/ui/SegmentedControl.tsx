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
  layout?: 'equal' | 'auto'
  class?: string
}

const GRID_COLS_CLASS: Record<number, string> = {
  2: 'grid-cols-2',
  3: 'grid-cols-3',
  4: 'grid-cols-4',
  5: 'grid-cols-5',
}

export function SegmentedControl<T extends string>(props: SegmentedControlProps<T>): JSX.Element {
  const colsClass = () =>
    props.layout === 'auto'
      ? 'grid-flow-col auto-cols-auto'
      : (GRID_COLS_CLASS[props.options.length] ?? 'grid-flow-col auto-cols-fr')

  return (
    <BraceSegmentedControl.Root
      aria-label={props.ariaLabel}
      value={props.value}
      onValueChange={(next) => {
        if (props.options.some((opt) => opt.value === next)) {
          props.onValueChange(next as T)
        }
      }}
      class={[
        'relative isolate grid rounded-sm border border-pill-track-border bg-pill-track-bg p-0.5',
        colsClass(),
        props.class,
      ]}
    >
      <BraceSegmentedControl.Indicator class="pill-segment-indicator" />
      <For each={props.options}>
        {(option) => (
          <BraceSegmentedControl.Item
            value={option.value}
            class={['pill-segment-item', option.class]}
            style={option.style}
          >
            {option.label}
          </BraceSegmentedControl.Item>
        )}
      </For>
    </BraceSegmentedControl.Root>
  )
}
