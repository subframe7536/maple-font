import type { JSX } from '@solidjs/web'
import { createContext, createEffect, createMemo, createSignal, onSettled, useContext } from 'solid-js'

import { getCjkStylesheetHref, useI18n } from '../i18n'
import { type CjkLoadProgress, loadCjkFonts, loadSiteFonts } from '../lib/site-fonts'

export type FontLoadingPhase = 'loading' | 'failed' | 'fadingOut' | 'typing' | 'flying' | 'done'
export type CjkFontPhase = 'idle' | 'loading' | 'loaded' | 'failed'
export type LocaleCurtainPhase = 'idle' | 'loading' | 'failed' | 'exiting'

interface FontStatusContextValue {
  ready: () => boolean
  settled: () => boolean
  phase: () => FontLoadingPhase
  progress: () => number
  retry: () => void
  skipIntro: () => void
  cjkPhase: () => CjkFontPhase
  cjkProgress: () => CjkLoadProgress
  localeCurtain: () => LocaleCurtainPhase
}

const FontStatusContext = createContext<FontStatusContextValue>()

// Matches FontLoadingCurtain TypewriterText timing: 10 chars * 72ms + brief admire pause.
export const CURTAIN_TYPE_SPEED_MS = 72
const CURTAIN_FADE_OUT_MS = 440
const CURTAIN_TYPE_TOTAL_MS = 10 * CURTAIN_TYPE_SPEED_MS + 300
const CURTAIN_FLY_MS = 920
export const LOCALE_CURTAIN_EXIT_MS = 420
const LOCALE_CURTAIN_MIN_MS = 260
const INTRO_SEEN_KEY = 'maple-font:intro-seen:v1'

const ZERO_CJK_PROGRESS: CjkLoadProgress = { loadedBytes: 0, totalBytes: 0, percent: 0 }

function hasSeenIntro(): boolean {
  if (typeof window === 'undefined') return false
  try {
    return window.sessionStorage.getItem(INTRO_SEEN_KEY) === '1'
  } catch {
    return false
  }
}

function markIntroSeen(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(INTRO_SEEN_KEY, '1')
  } catch {
    // Ignore storage quota or privacy restrictions.
  }
}

export function FontStatusProvider(props: { children?: JSX.Element }): JSX.Element {
  const { locale } = useI18n()
  const [phase, setPhase] = createSignal<FontLoadingPhase>('loading')
  const [progress, setProgress] = createSignal(0)
  const [attempt, setAttempt] = createSignal(0)

  const [cjkPhase, setCjkPhase] = createSignal<CjkFontPhase>('idle')
  const [cjkProgress, setCjkProgress] = createSignal<CjkLoadProgress>(ZERO_CJK_PROGRESS)
  const [cjkAttempt, setCjkAttempt] = createSignal(0)
  const [localeCurtain, setLocaleCurtain] = createSignal<LocaleCurtainPhase>('idle')
  const cachedCjkUrls = new Set<string>()

  let cjkAbort: AbortController | null = null
  let localeExitTimer: number | undefined
  let introFadeTimer: number | undefined
  let introTypeTimer: number | undefined
  let introFlyTimer: number | undefined
  let hasResolvedInitialLocale = false
  let lastLocaleUrl: string | null = null

  const clearIntroTimers = () => {
    if (typeof window === 'undefined') return
    if (introFadeTimer !== undefined) {
      window.clearTimeout(introFadeTimer)
      introFadeTimer = undefined
    }
    if (introTypeTimer !== undefined) {
      window.clearTimeout(introTypeTimer)
      introTypeTimer = undefined
    }
    if (introFlyTimer !== undefined) {
      window.clearTimeout(introFlyTimer)
      introFlyTimer = undefined
    }
  }

  const skipIntro = () => {
    const current = phase()
    if (current !== 'fadingOut' && current !== 'typing' && current !== 'flying') {
      return
    }
    clearIntroTimers()
    markIntroSeen()
    if (typeof document !== 'undefined') {
      document.documentElement.dataset.fontsReady = ''
    }
    setPhase('done')
  }

  const clearLocaleExitTimer = () => {
    if (localeExitTimer !== undefined && typeof window !== 'undefined') {
      window.clearTimeout(localeExitTimer)
      localeExitTimer = undefined
    }
  }

  const startLocaleCurtainExit = () => {
    clearLocaleExitTimer()
    if (typeof window === 'undefined' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setLocaleCurtain('idle')
      return
    }
    setLocaleCurtain('exiting')
    localeExitTimer = window.setTimeout(() => {
      localeExitTimer = undefined
      setLocaleCurtain('idle')
    }, LOCALE_CURTAIN_EXIT_MS)
  }

  const retry = () => {
    if (localeCurtain() === 'failed') {
      setCjkAttempt((value) => value + 1)
      return
    }
    if (phase() === 'failed') setAttempt((value) => value + 1)
  }

  const ready = createMemo(() => phase() === 'flying' || phase() === 'done')
  const settled = createMemo(() => phase() === 'done')
  const localeUrl = createMemo(() => getCjkStylesheetHref(locale()))
  // Memoize boolean so the scroll-lock effect only runs when lock state actually flips.
  const scrollLocked = createMemo(
    () => phase() !== 'done' || localeCurtain() === 'loading' || localeCurtain() === 'failed',
  )

  onSettled(() => () => {
    cjkAbort?.abort()
    clearLocaleExitTimer()
    clearIntroTimers()
  })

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
        const current = phase()
        if (localeCurtain() === 'idle' && (current === 'fadingOut' || current === 'typing' || current === 'flying')) {
          skipIntro()
          return
        }
        ev.preventDefault()
      }
      const preventScrollKeys = (ev: KeyboardEvent) => {
        const isScrollOrSkipKey =
          ev.key === 'Escape' ||
          ev.key === 'Enter' ||
          ev.key === 'ArrowUp' ||
          ev.key === 'ArrowDown' ||
          ev.key === 'PageUp' ||
          ev.key === 'PageDown' ||
          ev.key === 'Home' ||
          ev.key === 'End' ||
          (ev.key === ' ' && !(ev.target instanceof HTMLButtonElement))
        if (!isScrollOrSkipKey) {
          return
        }
        const current = phase()
        if (localeCurtain() === 'idle' && (current === 'fadingOut' || current === 'typing' || current === 'flying')) {
          skipIntro()
          return
        }
        if (ev.key !== 'Escape' && ev.key !== 'Enter') {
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

  // Load only core Latin & Nerd Font preview subsets on initial entry (never blocks on CJK).
  createEffect(
    () => attempt(),
    () => {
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
      const startTime = lastFrameTime
      const skipAnimation = prefersReduced || hasSeenIntro()
      const minLoadingMs = skipAnimation ? 0 : 320

      const startExitSequence = () => {
        if (cancelled || startedExit) {
          return
        }
        startedExit = true
        setProgress(100)

        const hasHeroWordmark = Boolean(document.querySelector('[data-hero-wordmark]'))
        if (skipAnimation || !hasHeroWordmark) {
          markIntroSeen()
          setPhase('done')
          document.documentElement.dataset.fontsReady = ''
          return
        }

        // Phase 1: fade hollow outline out to opacity 0.
        setPhase('fadingOut')
        introFadeTimer = window.setTimeout(() => {
          introFadeTimer = undefined
          if (cancelled) {
            return
          }
          // Phase 2: typewriter-reveal solid Maple Mono using the loaded VF font.
          setPhase('typing')
          introTypeTimer = window.setTimeout(() => {
            introTypeTimer = undefined
            if (cancelled) {
              return
            }
            // Phase 3: slowly fade curtain veil while gliding typed wordmark to hero h1.
            setPhase('flying')
            document.documentElement.dataset.fontsReady = ''
            introFlyTimer = window.setTimeout(() => {
              introFlyTimer = undefined
              if (!cancelled) {
                markIntroSeen()
                setPhase('done')
              }
            }, CURTAIN_FLY_MS + 40)
          }, CURTAIN_TYPE_TOTAL_MS)
        }, CURTAIN_FADE_OUT_MS)
      }

      const tickProgress = (now: number) => {
        if (cancelled || startedExit) {
          rafId = 0
          return
        }
        const dt = Math.min(0.05, Math.max(0.001, (now - lastFrameTime) / 1000))
        lastFrameTime = now
        const ceiling = allLoaded ? 100 : Math.min(99, targetProgress)
        const diff = ceiling - displayedProgress
        const speed = allLoaded ? 11 : 7
        const factor = 1 - Math.exp(-speed * dt)
        displayedProgress += diff * factor
        if (Math.abs(ceiling - displayedProgress) < 0.25) {
          displayedProgress = ceiling
        }
        setProgress(Math.round(displayedProgress))

        const elapsed = now - startTime
        if (allLoaded && displayedProgress >= 99.5 && elapsed >= minLoadingMs) {
          rafId = 0
          startExitSequence()
          return
        }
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

      loadSiteFonts(abortController.signal, (percent) => {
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
        clearIntroTimers()
      }
    },
  )

  // Stream CJK subsets with real byte-level progress once core fonts are ready.
  // Every language switch re-shows the loading curtain (briefly for cached/English locales,
  // or until the CJK subset finishes downloading for uncached locales).
  createEffect(
    () => ({ isReady: ready(), url: localeUrl(), retryTick: cjkAttempt() }),
    ({ isReady, url }) => {
      if (typeof document === 'undefined' || !isReady) {
        return
      }
      clearLocaleExitTimer()

      const isSwitch = hasResolvedInitialLocale && url !== lastLocaleUrl
      hasResolvedInitialLocale = true
      lastLocaleUrl = url

      const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      const minMs = prefersReduced ? 0 : LOCALE_CURTAIN_MIN_MS

      if (!url || cachedCjkUrls.has(url)) {
        setCjkPhase(url ? 'loaded' : 'idle')
        if (!isSwitch) {
          setLocaleCurtain('idle')
          if (!url) setCjkProgress(ZERO_CJK_PROGRESS)
          return
        }
        setLocaleCurtain('loading')
        setCjkProgress(ZERO_CJK_PROGRESS)
        const rafId = window.requestAnimationFrame(() => {
          setCjkProgress({ loadedBytes: 0, totalBytes: 0, percent: 100 })
        })
        const timerId = window.setTimeout(() => {
          startLocaleCurtainExit()
        }, minMs)
        return () => {
          window.cancelAnimationFrame(rafId)
          window.clearTimeout(timerId)
          clearLocaleExitTimer()
        }
      }

      cjkAbort?.abort()
      const controller = new AbortController()
      cjkAbort = controller
      let cancelled = false
      let minTimerId: number | undefined
      const startTime = performance.now()

      const showCurtain = isSwitch || localeCurtain() === 'loading' || localeCurtain() === 'failed'
      if (showCurtain) {
        setLocaleCurtain('loading')
      }

      setCjkPhase('loading')
      setCjkProgress(ZERO_CJK_PROGRESS)

      loadCjkFonts(url, controller.signal, (nextProgress) => {
        if (!cancelled) setCjkProgress(nextProgress)
      })
        .then((faces) => {
          if (cancelled) return
          for (const face of faces) document.fonts.add(face)
          cachedCjkUrls.add(url)
          setCjkProgress((prev) => ({
            loadedBytes: prev.totalBytes || prev.loadedBytes,
            totalBytes: prev.totalBytes || prev.loadedBytes,
            percent: 100,
          }))
          setCjkPhase('loaded')
          if (showCurtain) {
            const remaining = minMs - (performance.now() - startTime)
            if (remaining > 0) {
              minTimerId = window.setTimeout(() => {
                if (!cancelled) startLocaleCurtainExit()
              }, remaining)
            } else {
              startLocaleCurtainExit()
            }
          }
        })
        .catch((error) => {
          if (cancelled || (error instanceof DOMException && error.name === 'AbortError')) {
            return
          }
          console.error('CJK font loading failed:', error)
          setCjkPhase('failed')
          if (showCurtain) {
            setLocaleCurtain('failed')
          }
        })

      return () => {
        cancelled = true
        if (minTimerId !== undefined) {
          window.clearTimeout(minTimerId)
        }
        clearLocaleExitTimer()
        controller.abort()
        if (cjkAbort === controller) {
          cjkAbort = null
        }
      }
    },
  )

  // Toggle CJK Maple Mono font chain globally only after the locale subset finishes loading.
  createEffect(
    () => cjkPhase() === 'loaded',
    (loaded) => {
      if (typeof document === 'undefined') return
      if (loaded) {
        document.documentElement.dataset.cjkLoaded = ''
      } else {
        delete document.documentElement.dataset.cjkLoaded
      }
    },
  )

  return (
    <FontStatusContext
      value={{
        ready,
        settled,
        phase,
        progress,
        retry,
        skipIntro,
        cjkPhase,
        cjkProgress,
        localeCurtain,
      }}
    >
      {props.children}
    </FontStatusContext>
  )
}

export function useFontStatus(): FontStatusContextValue {
  return useContext(FontStatusContext)
}

export function useFontReady(): () => boolean {
  return useFontStatus().ready
}
