import type { JSX } from '@solidjs/web'
import { For, createEffect, createMemo, createSignal, onCleanup } from 'solid-js'

const CARET_BLINK_COUNT = 3
const CARET_BLINK_DURATION_S = 0.72

export const TYPEWRITER_SPEED = {
  eyebrow: 32,
  title: 26,
  copy: 14,
} as const

interface TypewriterTextProps {
  text: string
  /** Milliseconds per character. */
  speed?: number
  /** Optional delay in milliseconds before revealing after entering view. */
  delay?: number
  /** Start immediately on mount without waiting for IntersectionObserver. */
  immediate?: boolean
  /** Optional gate to delay reveal until fonts or parent state are ready. */
  active?: boolean
  /** Show a caret that tracks the active character and blinks 3 times after finishing (headings only). */
  caret?: boolean
  /** Kept for compatibility with callers; all reveals use fine-grained per-char opacity. */
  mode?: 'chars' | 'fade'
  class?: string
}

function positionCaret(
  caretEl: HTMLSpanElement | undefined,
  wrapEl: HTMLSpanElement | undefined,
  charEl: HTMLSpanElement | undefined,
  atEnd: boolean,
): void {
  if (!caretEl || !wrapEl || !charEl) {
    return
  }
  const wrapRect = wrapEl.getBoundingClientRect()
  const charRect = charEl.getBoundingClientRect()
  const caretHeight = Math.max(10, charRect.height * 0.88)
  const x = (atEnd ? charRect.right : charRect.left) - wrapRect.left + (atEnd ? 1 : 0)
  const y = charRect.top - wrapRect.top + (charRect.height - caretHeight) * 0.5
  caretEl.style.height = `${caretHeight}px`
  caretEl.style.transform = `translate3d(${x}px, ${y}px, 0)`
}

/**
 * Fine-grained SolidJS 2 typewriter reveal:
 * - Each character is laid out once inside a static `<span>` (zero reflow, zero duplicate sizer,
 *   zero whole-block translation).
 * - A single `requestAnimationFrame` loop updates only the newly revealed character's `opacity`
 *   in O(1) time. When `caret` is true (headings), the overlay caret follows the active character
 *   solidly while typing and blinks exactly 3 times after completion.
 */
export function TypewriterText(props: TypewriterTextProps): JSX.Element {
  let hostRef: HTMLSpanElement | undefined
  let caretRef: HTMLSpanElement | undefined
  let charEls: Array<HTMLSpanElement | undefined> = []

  const [hasEntered, setHasEntered] = createSignal(Boolean(props.immediate))

  const chars = createMemo(() => Array.from(props.text))
  const isReady = createMemo(() => hasEntered() && (props.active ?? true))

  createEffect(
    () => props.immediate,
    (immediate) => {
      if (typeof window === 'undefined' || immediate || hasEntered() || !hostRef) {
        return
      }
      const el = hostRef
      const observer = new IntersectionObserver(
        (entries) => {
          if (entries.some((entry) => entry.isIntersecting)) {
            setHasEntered(true)
            observer.disconnect()
          }
        },
        { threshold: 0.12, rootMargin: '0px 0px -30px 0px' },
      )
      observer.observe(el)
      onCleanup(() => observer.disconnect())
    },
  )

  createEffect(
    () => [chars(), isReady(), props.speed ?? 26, props.delay ?? 0, Boolean(props.caret)] as const,
    ([list, ready, speed, delay, caretEnabled]) => {
      if (typeof window === 'undefined') {
        return
      }
      charEls.length = list.length

      const hideAll = () => {
        for (let i = 0; i < list.length; i += 1) {
          const el = charEls[i]
          if (el) {
            el.style.opacity = '0'
          }
        }
      }

      const showAll = () => {
        for (let i = 0; i < list.length; i += 1) {
          const el = charEls[i]
          if (el) {
            el.style.opacity = '1'
          }
        }
      }

      const hideCaret = () => {
        if (caretRef) {
          caretRef.style.animation = 'none'
          caretRef.style.visibility = 'hidden'
          caretRef.style.opacity = '0'
        }
      }

      if (!ready || list.length === 0) {
        hideAll()
        hideCaret()
        return
      }

      const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      if (prefersReduced) {
        showAll()
        hideCaret()
        return
      }

      hideAll()
      hideCaret()

      let revealedCount = 0
      let caretVisible = false
      let rafId = 0
      let onBlinkEnd: (() => void) | undefined
      const activeCaretEl = caretRef
      const startAt = performance.now() + delay
      const msPerChar = Math.max(4, speed)

      const step = (now: number) => {
        const elapsed = now - startAt
        if (elapsed >= 0) {
          const target = Math.min(list.length, Math.floor(elapsed / msPerChar) + 1)
          const prevCount = revealedCount
          while (revealedCount < target) {
            const el = charEls[revealedCount]
            if (el) {
              el.style.opacity = '1'
            }
            revealedCount += 1
          }

          if (caretEnabled && activeCaretEl && (revealedCount > prevCount || !caretVisible)) {
            caretVisible = true
            activeCaretEl.style.animation = 'none'
            activeCaretEl.style.visibility = 'visible'
            activeCaretEl.style.opacity = '1'
            const idx = Math.max(0, revealedCount - 1)
            positionCaret(activeCaretEl, hostRef, charEls[idx], revealedCount > 0)
          }
        }

        if (revealedCount < list.length) {
          rafId = window.requestAnimationFrame(step)
        } else {
          rafId = 0
          if (caretEnabled && activeCaretEl) {
            void activeCaretEl.offsetWidth
            onBlinkEnd = () => {
              hideCaret()
            }
            activeCaretEl.addEventListener('animationend', onBlinkEnd, { once: true })
            activeCaretEl.style.animation = `maple-caret-blink ${CARET_BLINK_DURATION_S}s steps(1, end) ${CARET_BLINK_COUNT} forwards`
          }
        }
      }

      rafId = window.requestAnimationFrame(step)

      onCleanup(() => {
        if (rafId) {
          window.cancelAnimationFrame(rafId)
        }
        if (onBlinkEnd && activeCaretEl) {
          activeCaretEl.removeEventListener('animationend', onBlinkEnd)
        }
      })
    },
  )

  return (
    <span ref={hostRef} aria-label={props.text} class={`relative inline-block align-baseline ${props.class ?? ''}`}>
      <span aria-hidden="true">
        <For each={chars()}>
          {(ch, idx) => (
            <span
              ref={(el) => {
                charEls[idx()] = el
              }}
              class="maple-tw-char"
            >
              {ch}
            </span>
          )}
        </For>
      </span>
      {Boolean(props.caret) && (
        <span
          ref={caretRef}
          aria-hidden="true"
          class="maple-typewriter-caret"
          style={{ visibility: 'hidden', opacity: '0' }}
        />
      )}
    </span>
  )
}
