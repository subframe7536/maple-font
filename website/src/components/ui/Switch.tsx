import { Switch as BraceSwitch } from 'brace-ui/switch'
import type { JSX } from '@solidjs/web'

export interface SwitchProps {
  checked: boolean
  onCheckedChange: (checked: boolean) => void
  tone?: 'accent' | 'sage' | 'ink'
  surface?: 'bg' | 'surface'
  ariaLabel?: string
  class?: string
}

const CHECKED_CLASS: Record<NonNullable<SwitchProps['tone']>, string> = {
  accent: 'data-checked:(border-[var(--accent)] bg-[var(--accent)])',
  sage: 'data-checked:(border-[var(--sage)] bg-[var(--sage)])',
  ink: 'data-checked:(border-[var(--ink)] bg-[var(--ink)])',
}

const THUMB_CHECKED_CLASS: Record<NonNullable<SwitchProps['tone']>, string> = {
  accent: 'data-checked:(translate-x-4 bg-white)',
  sage: 'data-checked:(translate-x-4 bg-white)',
  ink: 'data-checked:(translate-x-4 bg-[var(--bg)])',
}

export function Switch(props: SwitchProps): JSX.Element {
  const tone = () => props.tone ?? 'accent'
  const surface = () => (props.surface === 'surface' ? 'bg-[var(--surface)]' : 'bg-[var(--bg)]')

  return (
    <BraceSwitch.Root
      aria-label={props.ariaLabel}
      checked={props.checked}
      onCheckedChange={props.onCheckedChange}
      class={`flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-[var(--border-strong)] p-0.5 transition-colors focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2) ${surface()} ${CHECKED_CLASS[tone()]} ${props.class ?? ''}`}
    >
      <BraceSwitch.Thumb
        class={`size-3.5 rounded-full bg-[var(--muted)] transition-[transform,background-color] duration-150 ${THUMB_CHECKED_CLASS[tone()]}`}
      />
    </BraceSwitch.Root>
  )
}
