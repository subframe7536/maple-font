import type { JSX } from '@solidjs/web'

import { TYPEWRITER_SPEED, TypewriterText } from '../TypewriterText'

export interface SectionHeaderProps {
  eyebrow: string
  title: string
  copy?: string
  dotTone?: 'accent' | 'accent-alt'
  as?: 'h1' | 'h2'
  class?: string
  copyClass?: string
}

export function SectionHeader(props: SectionHeaderProps): JSX.Element {
  return (
    <div class={props.class}>
      <p
        class="section-eyebrow"
        data-dot-tone={props.dotTone === 'accent-alt' ? 'accent-alt' : undefined}
      >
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
        <p class={['section-copy font-light', props.copyClass]}>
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
