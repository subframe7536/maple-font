import type { JSX } from '@solidjs/web'

import { useFontStatus } from '../hooks/use-font-ready.tsx'
import type { Theme } from '../hooks/use-theme.tsx'
import { buildPlaygroundPath, useI18n } from '../i18n'
import { InteractiveGlyphBg } from './InteractiveGlyphBg'
import { TypewriterText, TYPEWRITER_SPEED } from './TypewriterText'

interface HeroSectionProps {
  theme: () => Theme
}

export function HeroSection(props: HeroSectionProps): JSX.Element {
  const { locale, t } = useI18n()
  const { ready: fontReady, phase: fontPhase } = useFontStatus()
  let wordmarkRef: HTMLDivElement | undefined

  const updatePointer = (ev: PointerEvent) => {
    if (!wordmarkRef) {
      return
    }
    const rect = wordmarkRef.getBoundingClientRect()
    wordmarkRef.style.setProperty('--wire-x', `${ev.clientX - rect.left}px`)
    wordmarkRef.style.setProperty('--wire-y', `${ev.clientY - rect.top}px`)
    wordmarkRef.setAttribute('data-hover', 'true')
  }

  const clearPointer = () => {
    if (!wordmarkRef) {
      return
    }
    wordmarkRef.removeAttribute('data-hover')
  }

  return (
    <section
      id="overview"
      class="relative flex min-h-[calc(100svh-var(--header-height))] flex-col items-start justify-center overflow-hidden py-24 sm:py-32"
    >
      <InteractiveGlyphBg theme={props.theme} />

      {/* Soft radial gradient scrim matching --bg so headline & copy remain calm and legible */}
      <div aria-hidden="true" class="hero-scrim pointer-events-none absolute inset-0" />

      <div class="section-shell relative z-10 flex flex-col items-start text-left [transform:translateZ(0)]">
        {/* Typographic display wordmark with exact Maple Mono VF metric guides (leading 1.32 = 1020 - (-300)) */}
        <div class="relative inline-block pr-4">
          {/* Ascender (1020) — 0% */}
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '0ms' }}
            class="hero-metric-line pointer-events-none absolute inset-x-0 top-0 border-t border-dashed border-[var(--accent-line)]/75"
          />
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '0ms' }}
            class="hero-metric-label pointer-events-none absolute left-full top-0 hidden -translate-y-1/2 whitespace-nowrap pl-3 font-mono text-[10px] font-medium tracking-[0.04em] text-[var(--accent)]/85 sm:block"
          >
            {t('hero.badgeAsc')}
          </span>

          {/* Cap-height (740) — (1020-740)/1320 = 21.21% */}
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '80ms' }}
            class="hero-metric-line pointer-events-none absolute inset-x-0 top-[21.21%] border-t border-dashed border-[var(--accent-line)]"
          />
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '80ms' }}
            class="hero-metric-label pointer-events-none absolute left-full top-[21.21%] hidden -translate-y-1/2 whitespace-nowrap pl-3 font-mono text-[10px] font-medium tracking-[0.04em] text-[var(--accent)] sm:block"
          >
            {t('hero.badgeCap')}
          </span>

          {/* x-height (550) — (1020-550)/1320 = 35.61% */}
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '160ms' }}
            class="hero-metric-line pointer-events-none absolute inset-x-0 top-[35.61%] border-t border-dashed border-[var(--accent-line)]/75"
          />
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '160ms' }}
            class="hero-metric-label pointer-events-none absolute left-full top-[35.61%] hidden -translate-y-1/2 whitespace-nowrap pl-3 font-mono text-[10px] font-medium tracking-[0.04em] text-[var(--accent)]/85 sm:block"
          >
            {t('hero.badgeX')}
          </span>

          {/* Baseline (0) — 1020/1320 = 77.27% */}
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '240ms' }}
            class="hero-metric-line pointer-events-none absolute inset-x-0 top-[77.27%] border-t border-dashed border-[var(--accent-line)]"
          />
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '240ms' }}
            class="hero-metric-label pointer-events-none absolute left-full top-[77.27%] hidden -translate-y-1/2 whitespace-nowrap pl-3 font-mono text-[10px] font-medium tracking-[0.04em] text-[var(--accent)] sm:block"
          >
            {t('hero.badgeBase')}
          </span>

          {/* Descender (-300) — 100% */}
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '320ms' }}
            class="hero-metric-line pointer-events-none absolute inset-x-0 bottom-0 border-t border-dashed border-[var(--accent-line)]/75"
          />
          <span
            aria-hidden="true"
            data-visible={fontPhase() === 'done' ? 'true' : 'false'}
            style={{ '--metric-delay': '320ms' }}
            class="hero-metric-label pointer-events-none absolute left-full bottom-0 hidden translate-y-1/2 whitespace-nowrap pl-3 font-mono text-[10px] font-medium tracking-[0.04em] text-[var(--accent)]/85 sm:block"
          >
            {t('hero.badgeDesc')}
          </span>

          <div
            ref={wordmarkRef}
            class="hero-wordmark-wrap"
            onPointerEnter={updatePointer}
            onPointerMove={updatePointer}
            onPointerLeave={clearPointer}
          >
            <h1
              data-hero-wordmark="true"
              class={`hero-wordmark-solid font-mono text-[clamp(3.6rem,10.5vw,7.8rem)] font-bold leading-[1.32] tracking-[-0.03em] text-[var(--ink)] ${
                fontPhase() === 'done' ? 'opacity-100' : 'opacity-0'
              }`}
            >
              Maple Mono
            </h1>
            <span
              aria-hidden="true"
              class="hero-wordmark-wire whitespace-nowrap font-mono text-[clamp(3.6rem,10.5vw,7.8rem)] font-bold leading-[1.32] tracking-[-0.03em]"
            >
              Maple Mono
            </span>
            <span aria-hidden="true" class="hero-wordmark-reticle" />
          </div>
        </div>

        {/* All-italic slogan with natural single-space flow and terracotta "agent" */}
        <p class="mt-8 font-mono text-[clamp(1.25rem,2.5vw,1.75rem)] font-normal italic leading-[1.45] tracking-[-0.015em] text-[var(--ink)]">
          <span>{t('hero.sloganPrefix').trimEnd()}</span>{' '}
          <span class="agent-highlight">{t('hero.sloganAgent')}</span>{' '}
          <span>{t('hero.sloganSuffix').trimStart()}</span>
        </p>

        <p class="mt-6 max-w-[62ch] text-[15px] font-light leading-[1.85] text-[var(--muted)] sm:text-[16px]">
          <TypewriterText
            text={t('hero.subtitle')}
            immediate
            active={fontReady()}
            delay={320}
            speed={TYPEWRITER_SPEED.copy}
            caret={false}
          />
        </p>

        <div class="mt-10 flex flex-wrap items-center justify-start gap-3.5">
          <a
            href="https://github.com/subframe7536/maple-font/releases"
            target="_blank"
            rel="noreferrer"
            class="pill-primary"
          >
            <span class="i-lucide-download text-[14px]" />
            <span>{t('hero.download')}</span>
          </a>
          <a href={buildPlaygroundPath(locale())} class="pill-secondary">
            <span>{t('hero.playground')}</span>
            <span class="i-lucide-arrow-right text-[14px]" />
          </a>
        </div>
      </div>
    </section>
  )
}
