import type { JSX } from '@solidjs/web'
import { Show, createMemo } from 'solid-js'

import { TYPEWRITER_SPEED, TypewriterText } from '../TypewriterText'

export interface SectionHeaderProps {
  eyebrow: string
  title: string
  copy?: string
  dotTone?: 'accent' | 'accent-alt'
  as?: 'h1' | 'h2'
  inset?: boolean
  class?: string
  copyClass?: string
}

export function SectionHeader(props: SectionHeaderProps): JSX.Element {
  const eyebrowParts = createMemo(() => {
    const slashIndex = props.eyebrow.indexOf('/')
    if (slashIndex === -1) return null
    const prefix = props.eyebrow.slice(0, slashIndex).trim()
    const label = props.eyebrow.slice(slashIndex + 1).trim()
    if (!prefix || !label) return null
    return { prefix, label }
  })

  return (
    <div class={[props.inset !== false && 'text-rail', props.class]}>
      <p
        class="section-eyebrow"
        data-dot-tone={props.dotTone === 'accent-alt' ? 'accent-alt' : undefined}
      >
        <Show
          when={eyebrowParts()}
          fallback={<TypewriterText text={props.eyebrow} speed={TYPEWRITER_SPEED.eyebrow} />}
        >
          {(parts) => (
            <>
              <span class="section-eyebrow-num">{parts().prefix}</span>
              <span aria-hidden="true" class="section-eyebrow-sep">/</span>
              <TypewriterText text={parts().label} speed={TYPEWRITER_SPEED.eyebrow} />
            </>
          )}
        </Show>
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
