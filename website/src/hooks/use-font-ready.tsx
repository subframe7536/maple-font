import type { JSX } from '@solidjs/web'
import { createContext, createEffect, createMemo, createSignal, useContext } from 'solid-js'

import { getCjkStylesheetHref, useI18n } from '../i18n'
import { loadSiteFonts } from '../lib/site-fonts'

export type FontLoadingPhase = 'loading' | 'failed' | 'fadingOut' | 'typing' | 'flying' | 'done'

interface FontStatusContextValue {
  ready: () => boolean
  settled: () => boolean
  phase: () => FontLoadingPhase
  progress: () => number
  retry: () => void
}

const FontStatusContext = createContext<FontStatusContextValue>()

export const CURTAIN_TYPE_SPEED_MS = 72
const CURTAIN_EXIT_MS = 220

export function FontStatusProvider(props: { children?: JSX.Element }): JSX.Element {
  const { locale } = useI18n()
  const [phase, setPhase] = createSignal<FontLoadingPhase>('loading')
  const [progress, setProgress] = createSignal(0)
  const [attempt, setAttempt] = createSignal(0)
  const retry = () => {
    if (phase() === 'failed') setAttempt((value) => value + 1)
  }

  const ready = () => phase() === 'flying' || phase() === 'done'
  const settled = () => phase() === 'done'
  // Memoize boolean so the scroll-lock effect only runs when lock state actually flips.
  const scrollLocked = createMemo(() => phase() === 'loading' || phase() === 'failed')

  // Lock page scrolling until the curtain + hero wordmark staggered fly animation finishes.
  createEffect(
    () => scrollLocked(),
    (locked) => {
      if (typeof window === 'undefined' || typeof document === 'undefined' || !locked) {
        return
      }
      const html = document.documentElement
      const body = document.body
      const prevHtmlOverflow = html.style.overflow
      const prevBodyOverflow = body.style.overflow
      const prevBodyPaddingRight = body.style.paddingRight
      const prevOverscroll = html.style.overscrollBehavior
      const scrollbarWidth = Math.max(0, window.innerWidth - html.clientWidth)

      html.style.overflow = 'hidden'
      body.style.overflow = 'hidden'
      html.style.overscrollBehavior = 'none'
      if (scrollbarWidth > 0) {
        body.style.paddingRight = `${scrollbarWidth}px`
      }

      const preventScroll = (ev: Event) => {
        ev.preventDefault()
      }
      const preventScrollKeys = (ev: KeyboardEvent) => {
        if (
          ev.key === 'ArrowUp' ||
          ev.key === 'ArrowDown' ||
          ev.key === 'PageUp' ||
          ev.key === 'PageDown' ||
          ev.key === 'Home' ||
          ev.key === 'End' ||
          ev.key === ' '
        ) {
          ev.preventDefault()
        }
      }

      window.addEventListener('wheel', preventScroll, { passive: false })
      window.addEventListener('touchmove', preventScroll, { passive: false })
      window.addEventListener('keydown', preventScrollKeys)

      return () => {
        html.style.overflow = prevHtmlOverflow
        body.style.overflow = prevBodyOverflow
        body.style.paddingRight = prevBodyPaddingRight
        html.style.overscrollBehavior = prevOverscroll
        window.removeEventListener('wheel', preventScroll)
        window.removeEventListener('touchmove', preventScroll)
        window.removeEventListener('keydown', preventScrollKeys)
      }
    },
  )

  createEffect(
    () => ({ localeUrl: getCjkStylesheetHref(locale()), attempt: attempt() }),
    ({ localeUrl }) => {
      if (typeof document === 'undefined') return
      if (!document.fonts || typeof FontFace === 'undefined') {
        setPhase('failed')
        return
      }

      const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      const abortController = new AbortController()

      setPhase('loading')
      setProgress(0)
      delete document.documentElement.dataset.fontsReady

      let registered: FontFace[] = []
      let targetProgress = 0
      let displayedProgress = 0
      let allLoaded = false
      let cancelled = false
      let startedExit = false
      let rafId = 0
      let lastFrameTime = performance.now()
      let exitTimer: number | undefined

      const startExitSequence = () => {
        if (cancelled || startedExit) {
          return
        }
        startedExit = true
        setProgress(100)
        document.documentElement.dataset.fontsReady = 'true'

        if (prefersReduced) {
          setPhase('done')
          return
        }

        // Release interaction immediately once fonts hit 100% and fade out cleanly.
        setPhase('flying')
        exitTimer = window.setTimeout(() => {
          if (!cancelled) {
            setPhase('done')
          }
        }, CURTAIN_EXIT_MS)
      }

      const tickProgress = (now: number) => {
        if (cancelled || startedExit) {
          rafId = 0
          return
        }
        const dt = Math.min(0.05, Math.max(0.001, (now - lastFrameTime) / 1000))
        lastFrameTime = now
        if (allLoaded) {
          rafId = 0
          startExitSequence()
          return
        }
        const ceiling = Math.min(99, targetProgress)
        const diff = ceiling - displayedProgress
        const factor = 1 - Math.exp(-10 * dt)
        displayedProgress += diff * factor
        if (Math.abs(ceiling - displayedProgress) < 0.25) {
          displayedProgress = ceiling
        }
        setProgress(Math.round(displayedProgress))
        rafId = window.requestAnimationFrame(tickProgress)
      }

      rafId = window.requestAnimationFrame(tickProgress)

      const failLoading = () => {
        if (cancelled || allLoaded) return
        cancelled = true
        window.clearTimeout(timeoutTimer)
        window.cancelAnimationFrame(rafId)
        abortController.abort()
        setPhase('failed')
      }
      const timeoutTimer = window.setTimeout(failLoading, 8000)

      loadSiteFonts(localeUrl, abortController.signal, (percent) => {
        if (!cancelled) targetProgress = Math.min(99, percent)
      })
        .then((faces) => {
          if (cancelled) return
          registered = faces
          for (const face of faces) document.fonts.add(face)
          window.clearTimeout(timeoutTimer)
          allLoaded = true
          targetProgress = 100
        })
        .catch((error) => {
          if (cancelled) return
          console.error('Font loading failed:', error)
          failLoading()
        })

      return () => {
        cancelled = true
        abortController.abort()
        for (const face of registered) document.fonts.delete(face)
        if (rafId) {
          window.cancelAnimationFrame(rafId)
        }
        window.clearTimeout(timeoutTimer)
        if (exitTimer !== undefined) {
          window.clearTimeout(exitTimer)
        }
      }
    },
  )

  return (
    <FontStatusContext value={{ ready, settled, phase, progress, retry }}>
      {props.children}
    </FontStatusContext>
  )
}

export function useFontStatus(): FontStatusContextValue {
  const ctx = useContext(FontStatusContext)
  if (!ctx) {
    throw new Error('useFontStatus must be used inside FontStatusProvider')
  }
  return ctx
}

export function useFontReady(): () => boolean {
  return useFontStatus().ready
}
