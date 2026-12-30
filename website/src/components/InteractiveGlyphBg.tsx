import type { JSX } from '@solidjs/web'
import { createEffect, createSignal, onSettled } from 'solid-js'

import type { Theme } from '../hooks/use-theme.tsx'

const DESKTOP_MEDIA = '(min-width: 640px)'

// Single-width Latin, digits, symbols, math operators, and Greek letters natively in Maple Mono VF.
const LATIN_POOL = 'MapleMon0123456789@$%&QagilrZzfuy{}[]()<>/=+*?!#~'
const MATH_POOL = '∑∏∫∂∇∆√∞≈≠≡≤≥±×÷∈∉⊂⊃∪∩∀∃∅→←↔⇒⇔λμπσθΩαβγδφψω'

// Double-width (2:1) CJK glyphs already bundled in cjk-shared.css (zero extra downloads).
interface CjkEntry {
  glyph: string
  family: string
}

const CJK_POOL: readonly CjkEntry[] = [
  ...['枫', '木', '等', '宽', '字', '体', '优', '美', '阅', '读', '轻', '松'].map((glyph) => ({
    glyph,
    family: '"Maple Mono CJK CN"',
  })),
  ...['楓', '體', '優', '閱', '讀', '輕', '鬆'].map((glyph) => ({
    glyph,
    family: '"Maple Mono CJK TC"',
  })),
  ...['あ', 'い', 'う', 'え', 'お', 'か', 'の', 'め', 'ゆ', 'る', 'ア', 'カ', 'サ', 'ノ', 'ネ', 'メ', 'プ', 'ル', '書', '読'].map((glyph) => ({
    glyph,
    family: '"Maple Mono CJK JP"',
  })),
  ...['아', '름', '다', '운', '글', '꼴', '은', '더', '읽', '기', '편', '해', '요'].map((glyph) => ({
    glyph,
    family: '"Maple Mono CJK KR"',
  })),
]

const ACCENT_GLYPHS = new Set([
  '@',
  '$',
  '&',
  '%',
  'Q',
  '*',
  'λ',
  '∑',
  '∫',
  '∞',
  '∆',
  'π',
  'Ω',
  '⇒',
  '≠',
  '≈',
  '枫',
  '楓',
  '書',
  'あ',
  'の',
  'ア',
  'メ',
  '글',
])

const WEIGHT_BUCKETS = [200, 320, 480, 650, 800] as const

interface Cell {
  x: number
  y: number
  glyph: string
  family: string
}

function hash2d(x: number, y: number, seed: number): number {
  let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1442695041)
  n = (n ^ (n >>> 13)) >>> 0
  n = Math.imul(n, 1274126177) >>> 0
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295
}

interface InteractiveGlyphBgProps {
  theme: Theme
}

export function InteractiveGlyphBg(props: InteractiveGlyphBgProps): JSX.Element {
  let canvasRef: HTMLCanvasElement | undefined
  const [isDesktop, setIsDesktop] = createSignal(false)

  onSettled(() => {
    if (typeof window === 'undefined') {
      return
    }
    const mq = window.matchMedia(DESKTOP_MEDIA)
    const sync = () => setIsDesktop(mq.matches)
    sync()
    mq.addEventListener('change', sync)
    return () => mq.removeEventListener('change', sync)
  })

  createEffect(
    () => [props.theme, isDesktop()] as const,
    ([activeTheme, desktop]) => {
      if (typeof window === 'undefined' || !desktop || !canvasRef) {
        return
      }
      const canvas = canvasRef
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        return
      }

      const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      const isDark = activeTheme === 'dark'
      const radius = 260

      let width = 0
      let height = 0
      let dpr = 1
      let fontSize = 60
      let cells: Cell[] = []
      let targetX = -9999
      let targetY = -9999
      let currentX = -9999
      let currentY = -9999
      let rafId = 0

      const buildGrid = () => {
        const rect = canvas.getBoundingClientRect()
        width = Math.max(1, rect.width)
        height = Math.max(1, rect.height)
        dpr = Math.min(window.devicePixelRatio || 1, 2)
        canvas.width = Math.floor(width * dpr)
        canvas.height = Math.floor(height * dpr)
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

        // Large responsive glyphs filling the entire hero viewport edge to edge in 2:1 cells.
        fontSize = Math.round(Math.max(46, Math.min(72, width / 22)))
        const cellW = fontSize * 0.64
        const cellH = fontSize * 1.15
        const cols = Math.ceil(width / cellW) + 2
        const rows = Math.ceil(height / cellH) + 1
        const offsetX = (width - (cols - 1) * cellW) * 0.5
        const offsetY = (height - (rows - 1) * cellH) * 0.5

        cells = []
        for (let r = 0; r < rows; r += 1) {
          let c = 0
          while (c < cols) {
            const pick = hash2d(c, r, 11)
            // Mix ~20% CJK (2 cells wide), ~30% math/Greek, ~50% Latin/digits/symbols.
            if (pick < 0.2 && c + 1 < cols) {
              const entry = CJK_POOL[Math.floor(hash2d(c, r, 17) * CJK_POOL.length)]
              if (entry) {
                cells.push({
                  x: offsetX + (c + 0.5) * cellW,
                  y: offsetY + r * cellH,
                  glyph: entry.glyph,
                  family: `${entry.family}, "Maple Mono VF", monospace`,
                })
                c += 2
                continue
              }
            }
            if (pick < 0.5) {
              const idx = Math.floor(hash2d(c, r, 23) * MATH_POOL.length)
              cells.push({
                x: offsetX + c * cellW,
                y: offsetY + r * cellH,
                glyph: MATH_POOL[idx] ?? '∑',
                family: '"Maple Mono VF", monospace',
              })
            } else {
              const idx = Math.floor(hash2d(c, r, 7) * LATIN_POOL.length)
              cells.push({
                x: offsetX + c * cellW,
                y: offsetY + r * cellH,
                glyph: LATIN_POOL[idx] ?? 'M',
                family: '"Maple Mono VF", monospace',
              })
            }
            c += 1
          }
        }
      }

      const draw = () => {
        ctx.clearRect(0, 0, width, height)
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'

        const baseRgb = isDark ? '236 232 223' : '24 23 21'
        const accentRgb = isDark ? '224 110 77' : '217 93 57'
        const restAlpha = isDark ? 0.065 : 0.072
        const restAlphaStr = restAlpha.toFixed(3)
        const restFill = `rgb(${baseRgb} / ${restAlphaStr})`
        const alphaDelta = isDark ? 0.58 : 0.52
        const restWeight = WEIGHT_BUCKETS[0] ?? 200
        const radiusSq = radius * radius
        let lastFont = ''
        let lastFill = ''

        for (let i = 0; i < cells.length; i += 1) {
          const cell = cells[i]
          if (!cell) {
            continue
          }
          let influence = 0
          if (!prefersReduced) {
            const dx = cell.x - currentX
            if (dx > -radius && dx < radius) {
              const dy = cell.y - currentY
              if (dy > -radius && dy < radius) {
                const distSq = dx * dx + dy * dy
                if (distSq < radiusSq) {
                  const raw = 1 - Math.sqrt(distSq) / radius
                  influence = raw * raw * (3 - 2 * raw)
                }
              }
            }
          }
          const weight =
            influence === 0
              ? restWeight
              : (WEIGHT_BUCKETS[
                  Math.min(
                    WEIGHT_BUCKETS.length - 1,
                    Math.floor(influence * (WEIGHT_BUCKETS.length - 0.001)),
                  )
                ] ?? 200)
          const font = `${weight} ${fontSize}px ${cell.family}`
          if (font !== lastFont) {
            ctx.font = font
            lastFont = font
          }
          const fill =
            influence === 0
              ? restFill
              : `rgb(${influence > 0.5 && ACCENT_GLYPHS.has(cell.glyph) ? accentRgb : baseRgb} / ${(restAlpha + influence * alphaDelta).toFixed(3)})`
          if (fill !== lastFill) {
            ctx.fillStyle = fill
            lastFill = fill
          }
          ctx.fillText(cell.glyph, cell.x, cell.y)
        }
      }

      const tick = () => {
        currentX += (targetX - currentX) * 0.22
        currentY += (targetY - currentY) * 0.22
        draw()
        if (Math.abs(targetX - currentX) > 0.3 || Math.abs(targetY - currentY) > 0.3) {
          rafId = requestAnimationFrame(tick)
        } else {
          rafId = 0
        }
      }

      const schedule = () => {
        if (!rafId) {
          rafId = requestAnimationFrame(tick)
        }
      }

      const handlePointerMove = (e: PointerEvent) => {
        if (prefersReduced) {
          return
        }
        const rect = canvas.getBoundingClientRect()
        targetX = e.clientX - rect.left
        targetY = e.clientY - rect.top
        if (currentX < -1000) {
          currentX = targetX
          currentY = targetY
        }
        schedule()
      }

      const handlePointerLeave = () => {
        targetX = -9999
        targetY = -9999
        schedule()
      }

      const handleResize = () => {
        buildGrid()
        draw()
      }

      buildGrid()
      draw()

      let disposed = false
      const handleFontsLoaded = () => {
        if (!disposed) {
          draw()
        }
      }

      if ('fonts' in document) {
        document.fonts.ready.then(handleFontsLoaded)
        document.fonts.addEventListener('loadingdone', handleFontsLoaded)
      }

      window.addEventListener('pointermove', handlePointerMove, { passive: true })
      document.addEventListener('pointerleave', handlePointerLeave)
      window.addEventListener('resize', handleResize, { passive: true })

      return () => {
        disposed = true
        if (rafId) {
          cancelAnimationFrame(rafId)
        }
        if ('fonts' in document) {
          document.fonts.removeEventListener('loadingdone', handleFontsLoaded)
        }
        window.removeEventListener('pointermove', handlePointerMove)
        document.removeEventListener('pointerleave', handlePointerLeave)
        window.removeEventListener('resize', handleResize)
      }
    },
  )

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      class="pointer-events-none absolute inset-0 hidden h-full w-full sm:block"
    />
  )
}
