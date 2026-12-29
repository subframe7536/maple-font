import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createMemo, createSignal } from 'solid-js'

const CARET_BLINK_COUNT = 3
const CARET_BLINK_DURATION_S = 0.72

export const TYPEWRITER_SPEED = {
  eyebrow: 30,
  title: 24,
  copy: 11,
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
  let textRef: HTMLSpanElement | undefined

  const [entered, setEntered] = createSignal(false)
  const [settled, setSettled] = createSignal(false)

  const chars = createMemo(() => Array.from(props.text))
  const isReady = createMemo(() => (Boolean(props.immediate) || entered()) && (props.active ?? true))
  const shouldObserve = createMemo(() => !props.immediate && !entered())
  const shouldRenderChars = createMemo(() => isReady() && !settled())

  // Reset to character spans when text changes (e.g. locale switch).
  createEffect(
    () => props.text,
    () => {
      setSettled(false)
    },
  )

  createEffect(
    () => shouldObserve(),
    (observe) => {
      if (typeof window === 'undefined' || !observe || !hostRef) {
        return
      }
      const el = hostRef
      const observer = new IntersectionObserver(
        (entries) => {
          if (entries.some((entry) => entry.isIntersecting)) {
            setEntered(true)
          }
        },
        { threshold: 0.08, rootMargin: '0px 0px -16px 0px' },
      )
      observer.observe(el)
      return () => observer.disconnect()
    },
  )

  createEffect(
    () =>
      [
        chars(),
        shouldRenderChars(),
        props.speed ?? 26,
        props.delay ?? 0,
        Boolean(props.caret),
      ] as const,
    ([list, active, speed, delay, caretEnabled]) => {
      if (typeof window === 'undefined' || !active || !textRef) {
        return
      }
      // Reused characters can move when the locale changes. Follow live DOM order.
      const charEls = textRef.getElementsByTagName('span')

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

      if (!active || list.length === 0) {
        hideAll()
        hideCaret()
        return
      }

      const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      if (prefersReduced) {
        showAll()
        hideCaret()
        setSettled(true)
        return
      }

      hideAll()
      hideCaret()

      let revealedCount = 0
      let caretVisible = false
      let rafId = 0
      let blinkRafId = 0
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
            blinkRafId = window.requestAnimationFrame(() => {
              blinkRafId = 0
              onBlinkEnd = () => {
                hideCaret()
                setSettled(true)
              }
              activeCaretEl.addEventListener('animationend', onBlinkEnd, { once: true })
              activeCaretEl.style.animation = `maple-caret-blink ${CARET_BLINK_DURATION_S}s steps(1, end) ${CARET_BLINK_COUNT} forwards`
            })
          } else {
            // Collapse per-character <span> wrappers back to a single text node after reveal.
            setSettled(true)
          }
        }
      }

      rafId = window.requestAnimationFrame(step)

      return () => {
        if (rafId) {
          window.cancelAnimationFrame(rafId)
        }
        if (blinkRafId) {
          window.cancelAnimationFrame(blinkRafId)
        }
        if (onBlinkEnd && activeCaretEl) {
          activeCaretEl.removeEventListener('animationend', onBlinkEnd)
        }
      }
    },
  )

  return (
    <span ref={hostRef} aria-label={props.text} class={['relative inline-block align-baseline', props.class]}>
      <Show
        when={shouldRenderChars()}
        fallback={<span class={settled() ? undefined : 'opacity-0'}>{props.text}</span>}
      >
        <span ref={textRef} aria-hidden="true">
          <For each={chars()} keyed={false}>
            {(ch) => <span class="maple-tw-char">{ch()}</span>}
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
      </Show>
    </span>
  )
}
