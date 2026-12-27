import type { JSX } from '@solidjs/web'

import { useFontStatus } from '../hooks/use-font-ready.tsx'
import type { Theme } from '../hooks/use-theme.tsx'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { REPO_RELEASES_URL } from '../lib/release-matrix'
import { InteractiveGlyphBg } from './InteractiveGlyphBg'
import { TypewriterText, TYPEWRITER_SPEED } from './TypewriterText'

interface HeroSectionProps {
  theme: () => Theme
}

export function HeroSection(props: HeroSectionProps): JSX.Element {
  const { locale, t } = useI18n()
  const { ready: fontReady, phase: fontPhase } = useFontStatus()

  const sloganPrefix = () => t('hero.sloganPrefix').trimEnd()
  const sloganAgent = () => t('hero.sloganAgent')
  const sloganSuffix = () => t('hero.sloganSuffix').trimStart()
  const sloganStartDelay = 220
  const sloganSpeed = TYPEWRITER_SPEED.title
  const agentDelay = () => sloganStartDelay + (Array.from(sloganPrefix()).length + 1) * sloganSpeed
  const suffixDelay = () => agentDelay() + (Array.from(sloganAgent()).length + 1) * sloganSpeed

  return (
    <section
      id="overview"
      class="hero-min-h relative flex flex-col items-start justify-center overflow-hidden py-24 sm:py-32"
    >
      <InteractiveGlyphBg theme={props.theme} />

      <div class="section-shell relative flex flex-col items-start text-left">
        {/* Frosted radial scrim scoped strictly to the hero text block (no backdrop-root wrapper so blur samples InteractiveGlyphBg) */}
        <div aria-hidden="true" class="hero-scrim pointer-events-none" />

        <div class="relative z-10 flex flex-col items-start">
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

          <h1
            data-hero-wordmark="true"
            class={`font-mono text-[clamp(3.6rem,10.5vw,7.8rem)] font-bold leading-[1.32] tracking-[-0.03em] text-[var(--ink)] ${
              fontPhase() === 'done' ? 'opacity-100' : 'opacity-0'
            }`}
          >
            Maple Mono
          </h1>
        </div>

        {/* All-italic slogan with typewriter reveal triggered together with subtitle */}
        <p class="mt-8 font-mono text-[clamp(1.25rem,2.5vw,1.75rem)] font-normal italic leading-[1.45] tracking-[-0.015em] text-[var(--ink)]">
          <TypewriterText
            text={sloganPrefix()}
            immediate
            active={fontReady()}
            delay={sloganStartDelay}
            speed={sloganSpeed}
            caret={false}
          />{' '}
          <span class="agent-highlight">
            <TypewriterText
              text={sloganAgent()}
              immediate
              active={fontReady()}
              delay={agentDelay()}
              speed={sloganSpeed}
              caret={false}
            />
          </span>{' '}
          <TypewriterText
            text={sloganSuffix()}
            immediate
            active={fontReady()}
            delay={suffixDelay()}
            speed={sloganSpeed}
            caret
          />
        </p>

        <p class="mt-6 max-w-[58ch] text-[15px] font-light leading-[1.82] text-[var(--muted)] sm:text-[16px]">
          <TypewriterText
            text={t('hero.subtitle')}
            immediate
            active={fontReady()}
            delay={sloganStartDelay}
            speed={TYPEWRITER_SPEED.copy}
            caret={false}
          />
        </p>

        {/* Quiet typographic metadata line instead of marketing badges */}
        <p
          data-visible={fontPhase() === 'done' ? 'true' : 'false'}
          style={{ '--reveal-delay': '420ms' }}
          class="hero-reveal mt-5 font-mono text-[11.5px] tracking-[0.02em] text-[var(--subtle)]"
        >
          {t('hero.metaLine')}
        </p>

        <div
          data-visible={fontPhase() === 'done' ? 'true' : 'false'}
          style={{ '--reveal-delay': '520ms' }}
          class="hero-reveal mt-9 flex flex-wrap items-center justify-start gap-3.5"
        >
          <a href={buildChoosePath(locale())} class="pill-primary">
            <span class="i-lucide-download text-[14px]" />
            <span>{t('nav.getFont')}</span>
          </a>
          <a href={buildPlaygroundPath(locale())} class="pill-secondary">
            <span>{t('hero.playground')}</span>
            <span class="i-lucide-arrow-right text-[14px]" />
          </a>
          <a
            href={REPO_RELEASES_URL}
            target="_blank"
            rel="noreferrer"
            class="inline-flex items-center gap-1 px-1.5 py-2 font-mono text-[12.5px] text-[var(--muted)] underline decoration-[var(--border-strong)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
          >
            <span>{t('hero.releasesLink')}</span>
            <span class="i-lucide-arrow-up-right text-[13px]" />
          </a>
        </div>
        </div>
      </div>
    </section>
  )
}
