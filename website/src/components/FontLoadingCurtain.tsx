import type { JSX } from '@solidjs/web'
import { Show, createEffect, createSignal } from 'solid-js'

import { MAPLE_WORDMARK_PATH, MAPLE_WORDMARK_VIEWBOX } from '../data/wordmark-path'
import { CURTAIN_TYPE_SPEED_MS, useFontStatus } from '../hooks/use-font-ready.tsx'
import { TypewriterText } from './TypewriterText'

export function FontLoadingCurtain(): JSX.Element {
  const { phase, progress } = useFontStatus()
  let typedWrapRef: HTMLDivElement | undefined

  const [flyStyle, setFlyStyle] = createSignal<JSX.CSSProperties>({})
  const [flyHidden, setFlyHidden] = createSignal(false)

  createEffect(
    () => phase(),
    (currentPhase) => {
      if (typeof window === 'undefined') {
        return
      }
      if (currentPhase !== 'flying') {
        setFlyHidden(false)
        setFlyStyle({
          transform: 'translate3d(0px, 0px, 0px)',
          transition: 'none',
        })
        return
      }
      if (!typedWrapRef) {
        return
      }
      const target = document.querySelector<HTMLElement>('[data-hero-wordmark]')
      if (!target) {
        setFlyHidden(true)
        return
      }
      const originRect = typedWrapRef.getBoundingClientRect()
      const targetRect = target.getBoundingClientRect()
      if (
        originRect.width <= 0 ||
        targetRect.width <= 0 ||
        targetRect.bottom <= 0 ||
        targetRect.top >= window.innerHeight
      ) {
        setFlyHidden(true)
        return
      }
      const dx = targetRect.left - originRect.left
      const dy = targetRect.top - originRect.top
      setFlyStyle({
        transform: `translate3d(${dx}px, ${dy}px, 0px)`,
        transition: 'transform 780ms cubic-bezier(0.22, 1, 0.36, 1), opacity 300ms ease',
      })
    },
  )

  const showOutline = () => phase() === 'loading' || phase() === 'fadingOut'
  const showTyped = () => phase() === 'typing' || phase() === 'flying'

  return (
    <Show when={phase() !== 'done'}>
      <div aria-hidden="true" class="pointer-events-auto fixed inset-0 z-50">
        {/* Background veil fades out smoothly only after Maple Mono finishes typing */}
        <div
          class={`fixed inset-0 bg-[var(--bg)] transition-opacity duration-[780ms] ease-out ${
            phase() === 'flying' ? 'pointer-events-none opacity-0' : 'opacity-100'
          }`}
        />

        {/* Phase 1 & 2: calmly pulsing hollow vector Maple Mono SVG that fades out smoothly (no re-blink) */}
        <Show when={showOutline()}>
          <div class="pointer-events-none fixed inset-0 flex flex-col items-center justify-center px-6">
            <div
              class={`flex flex-col items-center gap-8 transition-opacity duration-[420ms] ease-out ${
                phase() === 'fadingOut' ? 'opacity-0' : 'opacity-100'
              }`}
            >
              <svg
                viewBox={MAPLE_WORDMARK_VIEWBOX}
                class="maple-outline-pulse h-auto w-[min(86vw,680px)] overflow-visible"
              >
                <defs>
                  <mask id="maple-loading-hollow-mask">
                    <path
                      d={MAPLE_WORDMARK_PATH}
                      fill="none"
                      stroke="#fff"
                      stroke-width="48"
                      stroke-linejoin="round"
                    />
                    <path d={MAPLE_WORDMARK_PATH} fill="#000" fill-rule="nonzero" />
                  </mask>
                </defs>
                <rect
                  x="-40"
                  y="-40"
                  width="5810"
                  height="1400"
                  fill="var(--ink)"
                  mask="url(#maple-loading-hollow-mask)"
                />
              </svg>

              {/* Hairline real-progress bar and larger numeric readout */}
              <div class="flex w-[min(72vw,360px)] flex-col items-center gap-3.5">
                <div class="h-[3px] w-full overflow-hidden rounded-full bg-[var(--border)]">
                  <div
                    class="h-full origin-left rounded-full bg-[var(--accent)]"
                    style={{
                      transform: `scaleX(${Math.max(0.015, progress() / 100)})`,
                    }}
                  />
                </div>
                <span class="font-mono text-[16px] font-medium tracking-[0.04em] tabular-nums text-[var(--muted)] sm:text-[18px]">
                  {progress()}%
                </span>
              </div>
            </div>
          </div>
        </Show>

        {/* Phase 3 & 4: typewriter-revealed real Maple Mono VF, then glide to Hero h1 */}
        <Show when={showTyped()}>
          <div class="pointer-events-none fixed inset-0 flex items-center justify-center">
            <div
              ref={typedWrapRef}
              class={`origin-top-left font-mono text-[clamp(3.6rem,10.5vw,7.8rem)] font-bold leading-[1.32] tracking-[-0.03em] text-[var(--ink)] will-change-transform ${
                phase() === 'flying' ? 'maple-flying-wordmark' : ''
              }`}
              style={{
                ...flyStyle(),
                opacity: flyHidden() ? 0 : 1,
              }}
            >
              <TypewriterText
                text="Maple Mono"
                immediate
                active
                speed={CURTAIN_TYPE_SPEED_MS}
                caret
              />
            </div>
          </div>
        </Show>
      </div>
    </Show>
  )
}
