import type { JSX } from '@solidjs/web'
import { createContext, createEffect, createSignal, onCleanup, useContext } from 'solid-js'

import { type Locale, syncCjkStylesheet, useI18n } from '../i18n'
import { withBase } from '../lib/base-path'

export type FontLoadingPhase = 'loading' | 'fadingOut' | 'typing' | 'flying' | 'done'

interface FontStatusContextValue {
  ready: () => boolean
  settled: () => boolean
  phase: () => FontLoadingPhase
  progress: () => number
}

const FontStatusContext = createContext<FontStatusContextValue>()

interface FontFileSpec {
  url: string
  /** Fallback byte size until Content-Length header arrives. */
  estimatedBytes: number
  descriptors: readonly string[]
  sample?: string
}

const LATIN_FONT_FILES: readonly FontFileSpec[] = [
  {
    url: '/fonts/MapleMono[wght]-VF.woff2',
    estimatedBytes: 171_932,
    descriptors: ['400 16px "Maple Mono VF"', '700 16px "Maple Mono VF"'],
  },
  {
    url: '/fonts/MapleMono-Italic[wght]-VF.woff2',
    estimatedBytes: 204_748,
    descriptors: ['italic 400 16px "Maple Mono VF"'],
  },
  {
    url: '/fonts/MapleMono-NF-preview.woff2',
    estimatedBytes: 3_192,
    descriptors: ['400 16px "Maple Preview NF"'],
  },
]

const CJK_FONT_META: Partial<
  Record<
    Locale,
    {
      prefix: string
      normalBytes: number
      italicBytes: number
    }
  >
> = {
  'zh-CN': { prefix: 'CN', normalBytes: 302_960, italicBytes: 7_940 },
  'zh-TW': { prefix: 'TC', normalBytes: 427_212, italicBytes: 8_984 },
  ja: { prefix: 'JP', normalBytes: 279_568, italicBytes: 7_516 },
  ko: { prefix: 'KR', normalBytes: 105_936, italicBytes: 4_160 },
}

// Matches FontLoadingCurtain TypewriterText timing: 10 chars * 72ms + brief admire pause.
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

async function downloadWithProgress(
  url: string,
  estimatedBytes: number,
  onProgress: (loaded: number, total: number) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(url, {
    mode: 'cors',
    credentials: 'omit',
    signal,
  })
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} loading ${url}`)
  }

  const contentLength = response.headers.get('content-length')
  const parsedTotal = contentLength ? Number.parseInt(contentLength, 10) : Number.NaN
  let total = Number.isFinite(parsedTotal) && parsedTotal > 0 ? parsedTotal : estimatedBytes

  if (!response.body) {
    const bytes = await response.arrayBuffer()
    const size = Math.max(bytes.byteLength, 1)
    onProgress(size, size)
    return
  }

  const reader = response.body.getReader()
  let loaded = 0
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) {
        break
      }
      if (value && value.byteLength > 0) {
        loaded += value.byteLength
        if (loaded > total) {
          total = loaded
        }
        onProgress(loaded, total)
      }
    }
  } finally {
    reader.releaseLock()
  }
  const finalSize = Math.max(loaded, total, 1)
  onProgress(finalSize, finalSize)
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
      const abortController = new AbortController()

      setPhase('loading')
      setProgress(0)
      delete document.documentElement.dataset.fontsReady

      const cjkLink = syncCjkStylesheet(activeLocale)
      const normalSample = t('hero.subtitle').slice(0, 16) || '中'
      const italicSample =
        `${t('hero.sloganPrefix')}${t('hero.sloganAgent')}${t('hero.sloganSuffix')}`.trim() || '中'

      const cjkMeta = cjkLink ? CJK_FONT_META[activeLocale] : undefined
      const fontFiles: FontFileSpec[] = [...LATIN_FONT_FILES]
      if (cjkMeta) {
        fontFiles.push(
          {
            url: `/fonts/MapleMono-${cjkMeta.prefix}-subset.woff2`,
            estimatedBytes: cjkMeta.normalBytes,
            descriptors: ['400 16px "Maple Mono CJK Subset"'],
            sample: normalSample,
          },
          {
            url: `/fonts/MapleMono-${cjkMeta.prefix}-Italic-subset.woff2`,
            estimatedBytes: cjkMeta.italicBytes,
            descriptors: ['italic 400 16px "Maple Mono CJK Subset"'],
            sample: italicSample,
          },
        )
      }

      const loadedByFile = new Array<number>(fontFiles.length).fill(0)
      const totalByFile = fontFiles.map((file) => file.estimatedBytes)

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
      const minLoadingMs = prefersReduced ? 0 : 420

      const recomputeProgress = () => {
        if (cancelled) {
          return
        }
        let sumLoaded = 0
        let sumTotal = 0
        for (let i = 0; i < fontFiles.length; i += 1) {
          sumLoaded += loadedByFile[i] ?? 0
          sumTotal += totalByFile[i] ?? 1
        }
        if (sumTotal <= 0) {
          return
        }
        // Keep 95%–100% reserved for font face activation after bytes finish streaming.
        const byteRatio = Math.min(1, sumLoaded / sumTotal)
        targetProgress = Math.max(targetProgress, byteRatio * 95)
      }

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
        const ceiling = allLoaded ? 100 : Math.min(96, targetProgress)
        const diff = ceiling - displayedProgress
        displayedProgress += diff * (allLoaded ? 0.24 : 0.18)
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

      // Safety fallback so slow or offline networks never block the site.
      const fallbackTimer = window.setTimeout(() => {
        abortController.abort()
        allLoaded = true
        targetProgress = 100
      }, 8000)

      const downloadTasks = fontFiles.map((file, index) =>
        downloadWithProgress(
          withBase(file.url),
          file.estimatedBytes,
          (loaded, total) => {
            loadedByFile[index] = loaded
            totalByFile[index] = total
            recomputeProgress()
          },
          abortController.signal,
        ).catch(() => {
          // Ensure progress reaches completion even if fetch fails (font API fallback still runs).
          loadedByFile[index] = totalByFile[index] ?? file.estimatedBytes
          recomputeProgress()
        }),
      )

      const sheetReady = cjkLink ? waitForStylesheet(cjkLink) : Promise.resolve()

      Promise.all([Promise.allSettled(downloadTasks), sheetReady])
        .then(() =>
          Promise.allSettled(
            fontFiles.flatMap((file) =>
              file.descriptors.map((desc) => document.fonts.load(desc, file.sample)),
            ),
          ),
        )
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
        abortController.abort()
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
