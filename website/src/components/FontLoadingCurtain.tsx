import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createSignal } from 'solid-js'

import { MAPLE_WORDMARK_PATH, MAPLE_WORDMARK_VIEWBOX } from '../data/wordmark-path'
import {
  CURTAIN_TYPE_SPEED_MS,
  LOCALE_CURTAIN_EXIT_MS,
  type FontLoadingPhase,
  useFontStatus,
} from '../hooks/use-font-ready.tsx'
import { useI18n } from '../i18n'
import { TypewriterText } from './TypewriterText'

const WORDMARK_TEXT = 'Maple Mono'
const WORDMARK_CHARS = Array.from(WORDMARK_TEXT)
const CHAR_FLY_DURATION_MS = 620
const CHAR_FLY_STAGGER_MS = 32

export function FontLoadingCurtain(): JSX.Element {
  const { phase, progress, retry, skipIntro, localeCurtain, cjkProgress } = useFontStatus()
  const { t } = useI18n()
  let typedWrapRef: HTMLDivElement | undefined

  const [flyDelta, setFlyDelta] = createSignal<{ dx: number; dy: number }>({ dx: 0, dy: 0 })
  const [flyActive, setFlyActive] = createSignal(false)
  const [flyHidden, setFlyHidden] = createSignal(false)

  const isLocaleMode = () => localeCurtain() !== 'idle'
  const activePhase = (): FontLoadingPhase => {
    const lc = localeCurtain()
    if (lc === 'loading') return 'loading'
    if (lc === 'failed') return 'failed'
    if (lc === 'exiting') return 'fadingOut'
    return phase()
  }
  const activeProgress = () => (isLocaleMode() ? cjkProgress().percent : progress())
  const veilFading = () => phase() === 'flying' || localeCurtain() === 'exiting'

  createEffect(
    () => phase(),
    (currentPhase) => {
      if (typeof window === 'undefined') {
        return
      }
      if (currentPhase !== 'flying') {
        setFlyHidden(false)
        setFlyActive(false)
        setFlyDelta({ dx: 0, dy: 0 })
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
      const updateDelta = () => {
        if (!typedWrapRef) {
          return false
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
          return false
        }
        setFlyHidden(false)
        setFlyDelta({
          dx: targetRect.left - originRect.left,
          dy: targetRect.top - originRect.top,
        })
        return true
      }

      if (!updateDelta()) {
        return
      }
      setFlyActive(false)
      // Re-measure if CJK subset swap or hero reflow shifts the target h1 mid-flight.
      const heroContent = target.closest('.section-shell') ?? target.closest('section')
      const resizeObserver =
        typeof ResizeObserver !== 'undefined' && heroContent
          ? new ResizeObserver(() => {
              updateDelta()
            })
          : null
      if (resizeObserver && heroContent) {
        resizeObserver.observe(heroContent)
      }
      const attrObserver =
        typeof MutationObserver !== 'undefined'
          ? new MutationObserver(() => {
              requestAnimationFrame(() => {
                updateDelta()
              })
            })
          : null
      attrObserver?.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['data-cjk-loaded'],
      })
      // Trigger on the next frame so each character span transitions from (0, 0) cleanly.
      const rafId = requestAnimationFrame(() => {
        setFlyActive(true)
      })
      return () => {
        cancelAnimationFrame(rafId)
        resizeObserver?.disconnect()
        attrObserver?.disconnect()
      }
    },
  )

  const charStyle = (index: number): JSX.CSSProperties => {
    const { dx, dy } = flyDelta()
    const active = flyActive()
    const delay = index * CHAR_FLY_STAGGER_MS
    return {
      transform: active ? `translate3d(${dx}px, ${dy}px, 0px)` : 'translate3d(0px, 0px, 0px)',
      transition: active
        ? `transform ${CHAR_FLY_DURATION_MS}ms cubic-bezier(0.22, 1, 0.36, 1) ${delay}ms`
        : 'none',
    }
  }

  const showOutline = () =>
    activePhase() === 'loading' || activePhase() === 'fadingOut' || activePhase() === 'failed'
  const showTyped = () => !isLocaleMode() && (phase() === 'typing' || phase() === 'flying')
  const canSkipIntro = () =>
    !isLocaleMode() && (phase() === 'fadingOut' || phase() === 'typing' || phase() === 'flying')

  return (
    <Show when={activePhase() !== 'done'}>
      <div
        aria-hidden={activePhase() === 'failed' || canSkipIntro() ? 'false' : 'true'}
        class={[
          'maple-curtain pointer-events-auto fixed inset-0 z-50',
          { 'cursor-pointer': canSkipIntro() },
        ]}
        data-phase={activePhase()}
        onClick={() => {
          if (canSkipIntro()) skipIntro()
        }}
      >
        {/* Background veil fades out smoothly only after Maple Mono finishes typing (or CJK finishes loading) */}
        <div
          style={
            isLocaleMode()
              ? { 'transition-duration': `${LOCALE_CURTAIN_EXIT_MS}ms` }
              : undefined
          }
          class={[
            'fixed inset-0 bg-bg transition-opacity duration-[920ms] ease-out',
            veilFading() ? 'pointer-events-none opacity-0' : 'opacity-100',
          ]}
        />

        <Show when={activePhase() === 'failed'}>
          <div class="maple-load-error fixed inset-0 z-1 flex flex-col items-center justify-center gap-6 px-6 text-center text-ink">
            <div role="alert">
              <div class="flex items-center justify-center gap-2.5 text-xl font-semibold">
                <span aria-hidden="true" class="i-lucide-wifi-off shrink-0 text-accent-ink" />
                {t('fontLoadError')}
              </div>
              <p class="mt-2 text-sm leading-relaxed text-muted">{t('fontLoadHint')}</p>
            </div>
            <button
              type="button"
              class="pill-primary px-6 py-3 text-sm"
              onClick={retry}
            >
              <span aria-hidden="true" class="i-lucide-refresh-cw" />
              {t('playground.retryBtn')}
            </button>
          </div>
        </Show>

        {/* Phase 1 & 2: calmly pulsing hollow vector Maple Mono SVG that fades out smoothly (no re-blink) */}
        <Show when={showOutline()}>
          <div
            aria-hidden="true"
            class="maple-load-progress pointer-events-none fixed inset-0 flex flex-col items-center justify-center px-6"
          >
            <div
              class={[
                'flex flex-col items-center gap-8 transition-opacity duration-[420ms] ease-out',
                activePhase() === 'fadingOut' ? 'opacity-0' : 'opacity-100',
              ]}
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
                      stroke="rgb(255 255 255)"
                      stroke-width="48"
                      stroke-linejoin="round"
                    />
                    <path d={MAPLE_WORDMARK_PATH} fill="rgb(0 0 0)" fill-rule="nonzero" />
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
                <div class="h-[3px] w-full overflow-hidden rounded-full bg-border">
                  <div
                    class={[
                      'h-full origin-left rounded-full bg-accent',
                      { 'transition-transform duration-150 ease-out': isLocaleMode() },
                    ]}
                    style={{
                      transform: `scaleX(${Math.max(0.015, activeProgress() / 100)})`,
                    }}
                  />
                </div>
                <span class="font-mono text-base font-medium tracking-wide tabular-nums text-muted sm:text-lg">
                  {activeProgress()}%
                </span>
              </div>
            </div>
          </div>
        </Show>

        {/* Phase 3 & 4: typewriter-revealed real Maple Mono VF, then staggered per-letter glide to Hero h1 */}
        <Show when={showTyped()}>
          <div class="pointer-events-none fixed inset-0 flex items-center justify-center">
            <div
              ref={typedWrapRef}
              class={[
                'origin-top-left whitespace-nowrap font-mono text-[clamp(2.65rem,11.8vw,9.2rem)] font-bold leading-[1.32] text-ink',
                { 'maple-flying-wordmark': phase() === 'flying' },
              ]}
              style={{
                opacity: flyHidden() ? 0 : 1,
                transition: 'opacity 300ms ease',
              }}
            >
              <Show
                when={phase() === 'flying'}
                fallback={
                  <TypewriterText
                    text={WORDMARK_TEXT}
                    immediate
                    active
                    speed={CURTAIN_TYPE_SPEED_MS}
                    caret
                  />
                }
              >
                <For each={WORDMARK_CHARS} keyed={false}>
                  {(char, index) => (
                    <span
                      class="inline-block whitespace-pre will-change-transform"
                      style={charStyle(index)}
                    >
                      {char()}
                    </span>
                  )}
                </For>
              </Show>
            </div>
          </div>
        </Show>

        <Show when={canSkipIntro()}>
          <div class="pointer-events-none fixed inset-x-0 bottom-8 z-20 flex justify-center px-6">
            <button
              type="button"
              onClick={(ev) => {
                ev.stopPropagation()
                skipIntro()
              }}
              class="pointer-events-auto inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border-strong bg-surface-elevated/90 px-4 py-1.5 font-mono text-xs text-muted shadow-sm backdrop-blur-sm transition-colors hover:(border-accent/50 text-ink)"
            >
              <span>{t('hero.skipIntro')}</span>
              <span aria-hidden="true" class="i-lucide-arrow-right text-xs" />
            </button>
          </div>
        </Show>
      </div>
    </Show>
  )
}
