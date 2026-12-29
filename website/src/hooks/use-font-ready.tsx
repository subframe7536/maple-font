import { useLocation } from '@solidjs/router'
import type { JSX } from '@solidjs/web'
import { createContext, createEffect, createMemo, createSignal, onSettled, useContext } from 'solid-js'

import { getCjkStylesheetHref, stripLocalePrefix, useI18n } from '../i18n'
import { type CjkLoadProgress, loadCjkFonts, loadSiteFonts } from '../lib/site-fonts'

export type FontLoadingPhase = 'loading' | 'failed' | 'fadingOut' | 'typing' | 'flying' | 'done'
export type CjkFontPhase = 'idle' | 'loading' | 'loaded' | 'failed'

const CJK_CONSENT_KEY = 'maple-mono-cjk-font-consent'

function readCjkConsent(): 'accepted' | 'declined' | null {
  if (typeof window === 'undefined') return null
  try {
    const value = window.sessionStorage.getItem(CJK_CONSENT_KEY)
    return value === 'accepted' || value === 'declined' ? value : null
  } catch {
    return null
  }
}

function writeCjkConsent(value: 'accepted' | 'declined'): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(CJK_CONSENT_KEY, value)
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

interface FontStatusContextValue {
  ready: () => boolean
  settled: () => boolean
  phase: () => FontLoadingPhase
  progress: () => number
  retry: () => void
  cjkPhase: () => CjkFontPhase
  cjkProgress: () => CjkLoadProgress
  cjkPromptOpen: () => boolean
  confirmCjkLoad: () => void
  dismissCjkPrompt: () => void
  cancelCjkLoad: () => void
}

const FontStatusContext = createContext<FontStatusContextValue>()

// Matches FontLoadingCurtain TypewriterText timing: 10 chars * 72ms + brief admire pause.
export const CURTAIN_TYPE_SPEED_MS = 72
const CURTAIN_FADE_OUT_MS = 440
const CURTAIN_TYPE_TOTAL_MS = 10 * CURTAIN_TYPE_SPEED_MS + 300
const CURTAIN_FLY_MS = 920

const ZERO_CJK_PROGRESS: CjkLoadProgress = { loadedBytes: 0, totalBytes: 0, percent: 0 }

export function FontStatusProvider(props: { children?: JSX.Element }): JSX.Element {
  const { locale } = useI18n()
  const location = useLocation()
  const [phase, setPhase] = createSignal<FontLoadingPhase>('loading')
  const [progress, setProgress] = createSignal(0)
  const [attempt, setAttempt] = createSignal(0)

  const [cjkPhase, setCjkPhase] = createSignal<CjkFontPhase>('idle')
  const [cjkProgress, setCjkProgress] = createSignal<CjkLoadProgress>(ZERO_CJK_PROGRESS)
  const [cjkPromptOpen, setCjkPromptOpen] = createSignal(false)
  const [cjkRetry, setCjkRetry] = createSignal(0)
  const [cjkConsented, setCjkConsented] = createSignal(false)

  const loadedCjkUrls = new Set<string>()
  let cjkAbort: AbortController | null = null

  const retry = () => {
    if (phase() === 'failed') setAttempt((value) => value + 1)
  }

  const ready = createMemo(() => phase() === 'flying' || phase() === 'done')
  const settled = createMemo(() => phase() === 'done')
  const localeUrl = createMemo(() => getCjkStylesheetHref(locale()))
  const isPlaygroundPage = createMemo(() => stripLocalePrefix(location.pathname) === '/playground')
  const shouldLoadCjk = createMemo(() => cjkConsented() || !isPlaygroundPage())
  // Memoize boolean so the scroll-lock effect only runs when lock state actually flips.
  const scrollLocked = createMemo(() => phase() !== 'done')

  onSettled(() => {
    if (readCjkConsent() === 'accepted') {
      setCjkConsented(true)
    }
    return () => {
      cjkAbort?.abort()
    }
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
          (ev.key === ' ' && !(ev.target instanceof HTMLButtonElement))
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
      let fadeTimer: number | undefined
      let typeTimer: number | undefined
      let flyTimer: number | undefined
      const startTime = lastFrameTime
      const minLoadingMs = prefersReduced ? 0 : 320

      const startExitSequence = () => {
        if (cancelled || startedExit) {
          return
        }
        startedExit = true
        setProgress(100)

        if (prefersReduced) {
          setPhase('done')
          document.documentElement.dataset.fontsReady = ''
          return
        }

        // Phase 1: fade hollow outline out to opacity 0.
        setPhase('fadingOut')
        fadeTimer = window.setTimeout(() => {
          if (cancelled) {
            return
          }
          // Phase 2: typewriter-reveal solid Maple Mono using the loaded VF font.
          setPhase('typing')
          typeTimer = window.setTimeout(() => {
            if (cancelled) {
              return
            }
            // Phase 3: slowly fade curtain veil while gliding typed wordmark to hero h1.
            setPhase('flying')
            document.documentElement.dataset.fontsReady = ''
            flyTimer = window.setTimeout(() => {
              if (!cancelled) {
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
        if (fadeTimer !== undefined) {
          window.clearTimeout(fadeTimer)
        }
        if (typeTimer !== undefined) {
          window.clearTimeout(typeTimer)
        }
        if (flyTimer !== undefined) {
          window.clearTimeout(flyTimer)
        }
      }
    },
  )

  // Only prompt before downloading CJK WOFF2 files on /playground; auto-load elsewhere.
  createEffect(
    () => ({
      isSettled: settled(),
      url: localeUrl(),
      autoLoad: shouldLoadCjk(),
    }),
    ({ isSettled, url, autoLoad }) => {
      if (typeof document === 'undefined' || !isSettled || !url || autoLoad) {
        setCjkPromptOpen(false)
        return
      }
      if (loadedCjkUrls.has(url)) {
        setCjkPhase('loaded')
        setCjkPromptOpen(false)
        return
      }
      const consent = readCjkConsent()
      if (consent === 'declined' || consent === 'accepted') {
        if (consent === 'declined') setCjkPromptOpen(false)
        return
      }
      setCjkPhase('idle')
      setCjkProgress(ZERO_CJK_PROGRESS)
      setCjkPromptOpen(true)
    },
  )

  // Stream CJK subsets with real byte-level progress (confirmed on /playground, auto-loaded elsewhere).
  createEffect(
    () => ({ isReady: ready(), url: localeUrl(), autoLoad: shouldLoadCjk(), retry: cjkRetry() }),
    ({ isReady, url, autoLoad }) => {
      if (typeof document === 'undefined' || !isReady || !url || !autoLoad) {
        return
      }
      if (loadedCjkUrls.has(url)) {
        setCjkPhase('loaded')
        setCjkPromptOpen(false)
        return
      }
      cjkAbort?.abort()
      const controller = new AbortController()
      cjkAbort = controller
      let cancelled = false

      setCjkPhase('loading')
      setCjkProgress(ZERO_CJK_PROGRESS)

      loadCjkFonts(url, controller.signal, (nextProgress) => {
        if (!cancelled) setCjkProgress(nextProgress)
      })
        .then((faces) => {
          if (cancelled) return
          for (const face of faces) document.fonts.add(face)
          loadedCjkUrls.add(url)
          setCjkProgress((prev) => ({
            loadedBytes: prev.totalBytes || prev.loadedBytes,
            totalBytes: prev.totalBytes || prev.loadedBytes,
            percent: 100,
          }))
          setCjkPhase('loaded')
          setCjkPromptOpen(false)
        })
        .catch((error) => {
          if (cancelled || (error instanceof DOMException && error.name === 'AbortError')) {
            return
          }
          console.error('CJK font loading failed:', error)
          setCjkPhase('failed')
        })

      return () => {
        cancelled = true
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

  const confirmCjkLoad = () => {
    writeCjkConsent('accepted')
    if (!cjkConsented()) {
      setCjkConsented(true)
    } else {
      setCjkRetry((n) => n + 1)
    }
  }

  const dismissCjkPrompt = () => {
    cjkAbort?.abort()
    cjkAbort = null
    writeCjkConsent('declined')
    setCjkConsented(false)
    setCjkPhase('idle')
    setCjkProgress(ZERO_CJK_PROGRESS)
    setCjkPromptOpen(false)
  }

  const cancelCjkLoad = () => {
    dismissCjkPrompt()
  }

  return (
    <FontStatusContext
      value={{
        ready,
        settled,
        phase,
        progress,
        retry,
        cjkPhase,
        cjkProgress,
        cjkPromptOpen,
        confirmCjkLoad,
        dismissCjkPrompt,
        cancelCjkLoad,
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
