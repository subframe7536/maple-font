import { Switch as BraceSwitch } from 'brace-ui/switch'
import type { JSX } from '@solidjs/web'

export interface SwitchProps {
  checked: boolean
  onCheckedChange: (checked: boolean) => void
  tone?: 'accent' | 'accent-alt'
  surface?: 'bg' | 'surface'
  ariaLabel?: string
  class?: string
}

const CHECKED_CLASS: Record<NonNullable<SwitchProps['tone']>, string> = {
  accent: 'data-checked:(border-accent bg-accent)',
  'accent-alt': 'data-checked:(border-accent-alt bg-accent-alt)',
}

const THUMB_CHECKED_CLASS: Record<NonNullable<SwitchProps['tone']>, string> = {
  accent: 'data-checked:(translate-x-4 bg-surface-elevated)',
  'accent-alt': 'data-checked:(translate-x-4 bg-surface-elevated)',
}

export function Switch(props: SwitchProps): JSX.Element {
  const tone = () => props.tone ?? 'accent-alt'
  const surface = () => (props.surface === 'surface' ? 'bg-surface' : 'bg-bg')

  return (
    <BraceSwitch.Root
      aria-label={props.ariaLabel}
      checked={props.checked}
      onCheckedChange={props.onCheckedChange}
      class={[
        'flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-border-strong p-0.5 transition-colors focus-visible:(outline-2 outline-offset-2)',
        tone() === 'accent' ? 'focus-visible:outline-accent' : 'focus-visible:outline-accent-alt',
        surface(),
        CHECKED_CLASS[tone()],
        props.class,
      ]}
    >
      <BraceSwitch.Thumb
        class={[
          'size-3.5 rounded-full bg-muted transition-[transform,background-color] duration-150',
          THUMB_CHECKED_CLASS[tone()],
        ]}
      />
    </BraceSwitch.Root>
  )
}
