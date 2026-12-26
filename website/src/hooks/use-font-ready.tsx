import type { JSX } from '@solidjs/web'
import { createContext, createEffect, createSignal, onCleanup, useContext } from 'solid-js'

import { syncCjkStylesheet, useI18n } from '../i18n'

export type FontLoadingPhase = 'loading' | 'fadingOut' | 'typing' | 'flying' | 'done'

interface FontStatusContextValue {
  ready: () => boolean
  settled: () => boolean
  phase: () => FontLoadingPhase
  progress: () => number
}

const FontStatusContext = createContext<FontStatusContextValue>()

interface FontTask {
  spec: string
  weight: number
  sample?: string
}

const LATIN_TASKS: readonly FontTask[] = [
  { spec: '400 16px "Maple Mono VF"', weight: 168 },
  { spec: '700 16px "Maple Mono VF"', weight: 120 },
  { spec: 'italic 400 16px "Maple Mono VF"', weight: 200 },
  { spec: '400 16px "Maple Preview NF"', weight: 12 },
]

// Matches FontLoadingCurtain TypewriterText timing: 10 chars * 68ms + brief admire pause.
export const CURTAIN_TYPE_SPEED_MS = 72
const CURTAIN_FADE_OUT_MS = 440
const CURTAIN_TYPE_TOTAL_MS = 10 * CURTAIN_TYPE_SPEED_MS + 300
const CURTAIN_FLY_MS = 780

function waitForStylesheet(link: HTMLLinkElement): Promise<void> {
  if (link.sheet) {
    return Promise.resolve()
  }
  return new Promise((resolve) => {
    const onDone = () => {
      link.removeEventListener('load', onDone)
      link.removeEventListener('error', onDone)
      resolve()
    }
    link.addEventListener('load', onDone, { once: true })
    link.addEventListener('error', onDone, { once: true })
  })
}

export function FontStatusProvider(props: { children?: JSX.Element }): JSX.Element {
  const { locale, t } = useI18n()
  const [phase, setPhase] = createSignal<FontLoadingPhase>('loading')
  const [progress, setProgress] = createSignal(0)

  const ready = () => phase() === 'flying' || phase() === 'done'
  const settled = () => phase() === 'done'

  createEffect(
    () => locale(),
    (activeLocale) => {
      if (typeof document === 'undefined' || !('fonts' in document)) {
        setProgress(100)
        setPhase('done')
        return
      }

      const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches

      setPhase('loading')
      setProgress(0)
      delete document.documentElement.dataset.fontsReady

      const cjkLink = syncCjkStylesheet(activeLocale)
      const normalSample = t('hero.subtitle').slice(0, 16) || '中'
      const italicSample =
        `${t('hero.sloganPrefix')}${t('hero.sloganAgent')}${t('hero.sloganSuffix')}`.trim() || '中'

      const cjkTasks: readonly FontTask[] = cjkLink
        ? [
            {
              spec: '400 16px "Maple Mono CJK Subset"',
              weight: 280,
              sample: normalSample,
            },
            {
              spec: 'italic 400 16px "Maple Mono CJK Subset"',
              weight: 16,
              sample: italicSample,
            },
          ]
        : []

      const totalWeight =
        LATIN_TASKS.reduce((acc, task) => acc + task.weight, 0) +
        cjkTasks.reduce((acc, task) => acc + task.weight, 0)

      let loadedWeight = 0
      let targetProgress = 0
      let displayedProgress = 0
      let allLoaded = false
      let cancelled = false
      let startedExit = false
      let rafId = 0
      let fadeTimer: number | undefined
      let typeTimer: number | undefined
      let flyTimer: number | undefined
      const startTime = performance.now()
      const minLoadingMs = prefersReduced ? 0 : 520

      const startExitSequence = () => {
        if (cancelled || startedExit) {
          return
        }
        startedExit = true
        setProgress(100)

        if (prefersReduced) {
          setPhase('done')
          document.documentElement.dataset.fontsReady = 'true'
          return
        }

        // Phase 1: blink hollow outline out to opacity 0.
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
            document.documentElement.dataset.fontsReady = 'true'
            flyTimer = window.setTimeout(() => {
              if (!cancelled) {
                setPhase('done')
              }
            }, CURTAIN_FLY_MS + 40)
          }, CURTAIN_TYPE_TOTAL_MS)
        }, CURTAIN_FADE_OUT_MS)
      }

      const tickProgress = () => {
        if (cancelled || startedExit) {
          rafId = 0
          return
        }
        const ceiling = allLoaded ? 100 : Math.min(94, targetProgress)
        const diff = ceiling - displayedProgress
        displayedProgress += diff * (allLoaded ? 0.22 : 0.14)
        if (Math.abs(ceiling - displayedProgress) < 0.35) {
          displayedProgress = ceiling
        }
        setProgress(Math.round(displayedProgress))

        const elapsed = performance.now() - startTime
        if (allLoaded && displayedProgress >= 99.5 && elapsed >= minLoadingMs) {
          rafId = 0
          startExitSequence()
          return
        }
        rafId = window.requestAnimationFrame(tickProgress)
      }

      rafId = window.requestAnimationFrame(tickProgress)

      const markDone = (weight: number) => {
        if (cancelled) {
          return
        }
        loadedWeight += weight
        targetProgress = Math.min(96, (loadedWeight / totalWeight) * 100)
      }

      // Safety fallback so slow or offline networks never block the site.
      const fallbackTimer = window.setTimeout(() => {
        allLoaded = true
        targetProgress = 100
        startExitSequence()
      }, 3600)

      const latinPromise = Promise.allSettled(
        LATIN_TASKS.map((task) => document.fonts.load(task.spec).finally(() => markDone(task.weight))),
      )
      const cjkPromise = cjkLink
        ? waitForStylesheet(cjkLink).then(() =>
            Promise.allSettled(
              cjkTasks.map((task) =>
                document.fonts.load(task.spec, task.sample).finally(() => markDone(task.weight)),
              ),
            ),
          )
        : Promise.resolve([])

      Promise.allSettled([latinPromise, cjkPromise])
        .then(() => document.fonts.ready)
        .then(() => {
          if (cancelled) {
            return
          }
          allLoaded = true
          targetProgress = 100
        })
        .catch(() => {
          if (cancelled) {
            return
          }
          allLoaded = true
          targetProgress = 100
        })

      onCleanup(() => {
        cancelled = true
        if (rafId) {
          window.cancelAnimationFrame(rafId)
        }
        window.clearTimeout(fallbackTimer)
        if (fadeTimer !== undefined) {
          window.clearTimeout(fadeTimer)
        }
        if (typeTimer !== undefined) {
          window.clearTimeout(typeTimer)
        }
        if (flyTimer !== undefined) {
          window.clearTimeout(flyTimer)
        }
      })
    },
  )

  return (
    <FontStatusContext value={{ ready, settled, phase, progress }}>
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
