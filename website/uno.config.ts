import lucideIcons from '@iconify-json/lucide/icons.json' with { type: 'json' }
import { defineConfig, presetIcons, presetWind3, transformerVariantGroup } from 'unocss'
import { presetInView } from 'unocss-preset-inview'

// Normalize brace-ui state attributes without splitting nested selectors.
function normalizeDataVariants(token: string): string {
  let start = 0
  let depth = 0
  const variants: string[] = []
  for (let index = 0; index < token.length; index += 1) {
    const char = token[index]
    if (char === '\\') {
      index += 1
    } else if (char === '[' || char === '(') {
      depth += 1
    } else if (char === ']' || char === ')') {
      depth -= 1
    } else if (char === ':' && depth === 0) {
      variants.push(
        token
          .slice(start, index)
          .replace(/^((?:(?:group|peer|not|has|in|is)-)*data-)([\w-]+)(\/[^/]+)?$/, '$1[$2]$3'),
      )
      start = index + 1
    }
  }

  const normalized: string[] = []
  for (let index = 0; index < variants.length; index += 1) {
    const variant = variants[index] ?? ''
    const next = variants[index + 1]
    const data = /^data-\[(.+)\]$/.exec(variant)?.[1]
    const selector =
      variant.startsWith('has-[') && variant.endsWith(']')
        ? `:has(${variant.slice(5, -1)})`
        : data && `[data-${data}]`
    if (selector && next?.startsWith('[&') && next.endsWith(']')) {
      normalized.push(`[&${selector}${next.slice(2, -1)}]`)
      index += 1
    } else if (variant.startsWith('[[') && variant.endsWith(']]')) {
      normalized.push(`[&${variant.slice(1, -1)}]`)
    } else {
      normalized.push(variant)
    }
  }
  return [...normalized, token.slice(start)].join(':')
}

export default defineConfig({
  preprocess: normalizeDataVariants,
  transformers: [transformerVariantGroup()],
  presets: [
    presetWind3({
      dark: 'class',
    }),
    presetInView(),
    presetIcons({
      scale: 1.1,
      collections: {
        lucide: () => lucideIcons,
      },
      extraProperties: {
        display: 'inline-block',
        'vertical-align': 'middle',
      },
    }),
  ],
  theme: {
    borderRadius: {
      xs: 'var(--radius-xs)',
      sm: 'var(--radius-sm)',
      md: 'var(--radius-md)',
      lg: 'var(--radius-lg)',
    },
    fontFamily: {
      mono: '"Maple Mono VF", var(--font-cjk-chain), ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, var(--font-cjk-fallback), monospace',
      'mono-nr':
        '"Maple Mono NR VF", "Maple Mono VF", var(--font-cjk-nr-chain), var(--font-cjk-chain), ui-monospace, SFMono-Regular, var(--font-cjk-fallback), monospace',
      'mono-sl':
        '"Maple Mono SL VF", "Maple Mono VF", var(--font-cjk-sl-chain), var(--font-cjk-chain), ui-monospace, SFMono-Regular, var(--font-cjk-fallback), monospace',
      sans: '"Maple Mono VF", var(--font-cjk-chain), ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, var(--font-cjk-fallback), monospace',
    },
  },
  rules: [
    [
      'hero-min-h',
      [
        ['min-height', 'calc(100vh - var(--header-height))'],
        ['min-height', 'calc(100svh - var(--header-height))'],
      ],
    ],
    [
      'playground-shell-h',
      [
        ['height', 'calc(100vh - var(--header-height))'],
        ['height', 'calc(100svh - var(--header-height))'],
      ],
    ],
    [
      'dialog-max-h',
      [
        ['max-height', '86vh'],
        ['max-height', '86svh'],
      ],
    ],
    [
      'export-panel-max-h',
      [
        ['max-height', '68vh'],
        ['max-height', '68svh'],
      ],
    ],
    [
      'ligature-display',
      [
        ['font-size', '6vw'],
        ['font-size', 'clamp(1.35rem, 6vw, 6.2rem)'],
        ['font-size', 'clamp(1.35rem, 8.2cqw, 6.2rem)'],
      ],
    ],
    [
      /^(bg|text|border|border-t|border-b|border-l|border-r|border-x|border-y|decoration|outline|ring|fill|stroke)-\[var\((--[a-z0-9-]+)\)\]\/(\d+(?:\.\d+)?)$/,
      ([, kind, variable, alpha]) => {
        const color =
          variable === '--accent-line' || variable === '--sage-soft'
            ? `var(${variable}-${alpha})`
            : `rgba(var(${variable}-rgb), ${Number(alpha) / 100})`
        if (kind === 'bg') return { 'background-color': color }
        if (kind === 'text') return { color }
        if (kind === 'border') return { 'border-color': color }
        if (kind === 'border-t') return { 'border-top-color': color }
        if (kind === 'border-b') return { 'border-bottom-color': color }
        if (kind === 'border-l') return { 'border-left-color': color }
        if (kind === 'border-r') return { 'border-right-color': color }
        if (kind === 'border-x') {
          return { 'border-left-color': color, 'border-right-color': color }
        }
        if (kind === 'border-y') {
          return { 'border-top-color': color, 'border-bottom-color': color }
        }
        if (kind === 'decoration') return { 'text-decoration-color': color }
        if (kind === 'outline') return { 'outline-color': color }
        if (kind === 'fill') return { fill: color }
        if (kind === 'stroke') return { stroke: color }
        return undefined
      },
    ],
  ],
  shortcuts: [
    {
      'section-shell': 'mx-auto w-full max-w-[1160px] px-5 sm:px-10 lg:px-12',
      'section-eyebrow':
        'font-mono text-[11px] font-medium tracking-[0.14em] uppercase text-[var(--muted)] flex items-center gap-2',
      'section-title':
        'mt-3 font-mono text-[clamp(1.65rem,2.8vw,2.2rem)] font-bold leading-[1.18] tracking-[-0.025em] text-[var(--ink)]',
      'section-copy': 'mt-4 max-w-[44ch] text-[15px] leading-[1.72] text-[var(--muted)]',
      'editorial-rule': 'border-t border-[var(--border)]',
      'editorial-section': 'editorial-rule py-16 sm:py-24 lg:py-28',
      'pill-primary':
        'inline-flex h-10 items-center justify-center gap-2 rounded-full border border-[var(--cta-border)] bg-[var(--cta-bg)] px-5 font-mono text-[13px] font-semibold text-[var(--cta-ink)] transition-colors hover:opacity-90 focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2)',
      'pill-secondary':
        'inline-flex h-10 items-center justify-center gap-2 rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/80 px-5 font-mono text-[13px] font-medium text-[var(--ink)] backdrop-blur-[2px] transition-colors hover:(bg-[var(--surface)] border-[var(--ink)]/30) focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2)',
      'specimen-card':
        'rounded-lg border border-[var(--border)] bg-[var(--surface)]/92 shadow-[0_1px_0_rgba(0,0,0,0.02)] backdrop-blur-[2px]',
      'pill-track':
        'relative isolate inline-flex items-center rounded-full border border-[var(--pill-track-border)] bg-[var(--pill-track-bg)] p-1',
      'pill-tab':
        'relative z-10 min-h-7 cursor-pointer whitespace-nowrap rounded-full px-3.5 py-1 font-mono text-[11.5px] text-[var(--muted)] outline-none focus-visible:(outline-2 outline-[var(--accent)] outline-offset-0) transition-colors hover:text-[var(--ink)] data-[active]:(font-semibold text-[var(--ink)] hover:text-[var(--ink)])',
      'pill-tab-indicator':
        'pointer-events-none absolute top-1 left-0 z-0 h-[calc(100%-0.5rem)] w-[var(--active-tab-width)] translate-x-[var(--active-tab-left)] rounded-full border border-[var(--pill-active-border)] bg-[var(--pill-active-bg)] shadow-[0_1px_2px_rgba(0,0,0,0.08)] [transition-property:transform,width] duration-220 ease-out',
      'pill-segment-indicator':
        'pointer-events-none absolute z-0 rounded-full border border-[var(--pill-active-border)] bg-[var(--pill-active-bg)] shadow-[0_1px_2px_rgba(0,0,0,0.08)] top-[var(--segmented-control-indicator-top)] left-[var(--segmented-control-indicator-left)] w-[var(--segmented-control-indicator-width)] h-[var(--segmented-control-indicator-height)] [transition-property:top,left,width,height] duration-200 ease-out opacity-0 data-[visible]:opacity-100',
      'pill-segment-item':
        'relative z-10 min-h-7 cursor-pointer whitespace-nowrap rounded-full px-3 py-1 text-center font-mono text-[11.5px] text-[var(--muted)] outline-none focus-visible:(outline-2 outline-[var(--accent)] outline-offset-0) transition-colors hover:text-[var(--ink)] data-[checked]:(font-semibold text-[var(--ink)] hover:text-[var(--ink)])',
      'glyph-cell': 'aspect-square',
      'ligature-container': '[container-type:inline-size]',
      'agent-highlight':
        "text-[var(--accent)] italic font-bold [font-variation-settings:'wght'_700] underline decoration-[var(--accent-line)] decoration-2 underline-offset-[0.18em]",
      'animate-wave-weight':
        "animate-[maple-wave-weight_2.2s_ease-in-out_infinite] motion-reduce:(animate-none [font-variation-settings:'wght'_500])",
      'maple-editor-code': '[font-variant-ligatures:contextual] [tab-size:2]',
      'maple-typewriter-caret':
        'absolute top-0 left-0 w-[max(2px,0.075em)] rounded-full pointer-events-none bg-[var(--accent)]',
      'maple-tw-char': 'opacity-0 motion-reduce:!opacity-100',
      'maple-outline-pulse':
        'animate-[maple-outline-pulse_1.8s_ease-in-out_infinite] motion-reduce:(animate-none opacity-45)',
      'maple-load-error': '[font-family:system-ui,sans-serif]',
      'maple-page-reveal':
        'opacity-0 transition-opacity duration-560 ease-[cubic-bezier(0.22,1,0.36,1)] data-[ready=true]:opacity-100 motion-reduce:(opacity-100 transform-none transition-none)',
      'hero-metric-line':
        'origin-left scale-x-0 transition-transform duration-620 ease-[cubic-bezier(0.22,1,0.36,1)] [transition-delay:var(--metric-delay,0ms)] data-[visible=true]:scale-x-100 motion-reduce:(scale-x-100 transition-none)',
      'hero-metric-label':
        'opacity-0 transition-opacity duration-420 ease-out [transition-delay:calc(var(--metric-delay,0ms)+300ms)] data-[visible=true]:opacity-100 motion-reduce:(!opacity-100 !transition-none)',
      'hero-reveal':
        'opacity-0 transition-opacity duration-520 ease-[cubic-bezier(0.22,1,0.36,1)] [transition-delay:var(--reveal-delay,0ms)] data-[visible=true]:opacity-100 motion-reduce:(!opacity-100 !transition-none)',
    },
    [
      /^inview-(\d+)$/,
      ([, index]) => {
        const n = Math.max(1, Number(index))
        const delayMs = 140 + (n - 1) * 110
        return `opacity-0 transition-opacity duration-620 delay-[${delayMs}ms] ease-[cubic-bezier(0.22,1,0.36,1)] inview:opacity-100`
      },
    ],
  ],
})
