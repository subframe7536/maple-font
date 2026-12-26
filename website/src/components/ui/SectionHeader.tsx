import type { JSX } from '@solidjs/web'

import { TYPEWRITER_SPEED, TypewriterText } from '../TypewriterText'

export interface SectionHeaderProps {
  eyebrow: string
  title: string
  copy?: string
  dotTone?: 'accent' | 'sage'
  as?: 'h1' | 'h2'
  class?: string
  copyClass?: string
}

export function SectionHeader(props: SectionHeaderProps): JSX.Element {
  const dotColor = () =>
    props.dotTone === 'sage' ? 'bg-[var(--sage)]' : 'bg-[var(--accent)]'

  return (
    <div class={props.class}>
      <p class="section-eyebrow">
        <span class={`size-1.5 rounded-full ${dotColor()}`} />
        <TypewriterText text={props.eyebrow} speed={TYPEWRITER_SPEED.eyebrow} />
      </p>
      {props.as === 'h1' ? (
        <h1 class="section-title">
          <TypewriterText text={props.title} speed={TYPEWRITER_SPEED.title} delay={120} caret />
        </h1>
      ) : (
        <h2 class="section-title">
          <TypewriterText text={props.title} speed={TYPEWRITER_SPEED.title} delay={120} caret />
        </h2>
      )}
      {props.copy && (
        <p class={`section-copy font-light ${props.copyClass ?? ''}`}>
          <TypewriterText
            text={props.copy}
            speed={TYPEWRITER_SPEED.copy}
            delay={220}
            caret={false}
          />
        </p>
      )}
    </div>
  )
}
