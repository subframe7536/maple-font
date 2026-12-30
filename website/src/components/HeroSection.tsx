import { For } from 'solid-js'
import type { JSX } from '@solidjs/web'

import { useFontStatus } from '../hooks/use-font-ready.tsx'
import type { Theme } from '../hooks/use-theme.tsx'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { REPO_RELEASES_URL } from '../lib/release-matrix'
import { InteractiveGlyphBg } from './InteractiveGlyphBg'
import { TypewriterText, TYPEWRITER_SPEED } from './TypewriterText'

interface HeroSectionProps {
  theme: Theme
}

interface HeroMetricDef {
  bottom: string
  delay: string
  borderClass: string
  labelKey: 'hero.badgeAsc' | 'hero.badgeCap' | 'hero.badgeX' | 'hero.badgeBase' | 'hero.badgeDesc'
}

const HERO_METRICS: readonly HeroMetricDef[] = [
  { bottom: '1.02em', delay: '0ms', borderClass: 'border-accent/35', labelKey: 'hero.badgeAsc' },
  { bottom: '0.74em', delay: '80ms', borderClass: 'border-accent-line', labelKey: 'hero.badgeCap' },
  { bottom: '0.55em', delay: '160ms', borderClass: 'border-accent/35', labelKey: 'hero.badgeX' },
  { bottom: '0em', delay: '240ms', borderClass: 'border-accent-line', labelKey: 'hero.badgeBase' },
  { bottom: '-0.30em', delay: '320ms', borderClass: 'border-accent/35', labelKey: 'hero.badgeDesc' },
]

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
      class="hero-min-h relative flex flex-col items-start justify-center overflow-hidden py-14 sm:py-20"
    >
      <InteractiveGlyphBg theme={props.theme} />

      <div class="section-shell relative flex flex-col items-start text-left">
        {/* Frosted radial scrim scoped strictly to the hero text block (no backdrop-root wrapper so blur samples InteractiveGlyphBg) */}
        <div aria-hidden="true" class="hero-scrim pointer-events-none hidden sm:block" />

        <div class="relative z-10 flex flex-col items-start">
          {/* Typographic display wordmark with exact Maple Mono VF metric guides anchored to the real CSS baseline */}
          <h1
            data-hero-wordmark
            class={[
              'relative inline-block pr-4 whitespace-nowrap font-mono text-[clamp(2.4rem,10.5vw,7.8rem)] font-bold leading-[1.32] text-ink',
              fontPhase() === 'done' ? 'opacity-100' : 'opacity-0',
            ]}
          >
            <span class="relative z-10">Maple Mono</span><span
              aria-hidden="true"
              class="pointer-events-none relative z-0 inline-block h-0 w-0 align-baseline"
            >
              <For each={HERO_METRICS}>
                {(metric) => (
                  <>
                    <span
                      data-visible={fontPhase() === 'done'}
                      style={{
                        bottom: metric.bottom,
                        left: '-6em',
                        width: 'calc(6em + 1rem)',
                        '--metric-delay': metric.delay,
                      }}
                      class={[
                        'hero-metric-line pointer-events-none absolute translate-y-1/2 border-t border-dashed',
                        metric.borderClass,
                      ]}
                    />
                    <span
                      style={{ bottom: metric.bottom, left: '1rem' }}
                      class="pointer-events-none absolute hidden sm:block"
                    >
                      <span
                        data-visible={fontPhase() === 'done'}
                        style={{ '--metric-delay': metric.delay }}
                        class="hero-metric-label block translate-y-1/2 whitespace-nowrap pl-3 font-mono text-xs font-medium tracking-wide text-accent-ink"
                      >
                        {t(metric.labelKey)}
                      </span>
                    </span>
                  </>
                )}
              </For>
            </span>
          </h1>

        {/* All-italic slogan with typewriter reveal triggered together with subtitle */}
        <p class="mt-8 font-mono text-[clamp(1.25rem,2.5vw,1.75rem)] font-normal italic leading-normal text-ink">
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

        <p class="mt-6 max-w-[58ch] text-base font-light leading-relaxed text-muted">
          <TypewriterText
            text={t('hero.subtitle')}
            immediate
            active={fontReady()}
            delay={sloganStartDelay}
            speed={TYPEWRITER_SPEED.copy}
            caret={false}
          />
        </p>

        <div
          data-visible={fontPhase() === 'done'}
          style={{ '--reveal-delay': '180ms' }}
          class="hero-reveal mt-9 flex flex-wrap items-center justify-start gap-3.5"
        >
          <a href={buildChoosePath(locale())} class="pill-primary">
            <span class="i-lucide-download text-sm" />
            <span>{t('nav.getFont')}</span>
          </a>
          <a href={buildPlaygroundPath(locale())} class="pill-accent-alt">
            <span>{t('hero.playground')}</span>
            <span class="i-lucide-arrow-right text-sm" />
          </a>
          <a
            href={REPO_RELEASES_URL}
            target="_blank"
            rel="noreferrer"
            class="inline-flex items-center gap-1 px-1.5 py-2 font-mono text-xs text-muted underline decoration-border-strong underline-offset-4 transition-colors hover:(text-ink decoration-accent)"
          >
            <span>{t('hero.releasesLink')}</span>
            <span class="i-lucide-arrow-up-right text-sm" />
          </a>
        </div>
        </div>
      </div>
    </section>
  )
}
