import type { JSX } from '@solidjs/web'
import { For, createSignal, onSettled } from 'solid-js'

import {
  FOOTER_BASED_ON,
  FOOTER_BUILT_WITH,
  FOOTER_INSPIRED_BY,
} from '../data/samples'
import { buildPlaygroundPath, useI18n } from '../i18n'
import { withBase } from '../lib/base-path'
import { TypewriterText } from './TypewriterText'

export function SiteFooter(): JSX.Element {
  const { locale, t } = useI18n()
  let footerRef: HTMLElement | undefined
  const [entered, setEntered] = createSignal(false)

  onSettled(() => {
    if (typeof window === 'undefined' || !footerRef || entered()) {
      return
    }
    const el = footerRef
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setEntered(true)
          observer.disconnect()
        }
      },
      { threshold: 0.05 },
    )
    observer.observe(el)
    return () => observer.disconnect()
  })

  return (
    <footer ref={footerRef} class="editorial-rule bg-[var(--bg)] py-16">
      <div class="section-shell">
        <div class="grid grid-cols-1 gap-10 md:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)_minmax(0,0.96fr)]">
          {/* Brand & license */}
          <div class="space-y-3">
            <p class="font-mono text-[18px] font-bold tracking-[-0.025em] text-[var(--ink)]">
              <TypewriterText
                text="Maple Mono"
                immediate
                active={entered()}
                speed={28}
              />
            </p>
            <p class="font-mono text-[12px] font-light italic text-[var(--muted)]">
              <a
                href={withBase('/OFL.txt')}
                target="_blank"
                rel="license noreferrer"
                class="inline-flex items-center gap-1.5 underline decoration-[var(--border)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
              >
                <span aria-hidden="true" class="i-lucide-scale size-3.5 shrink-0" />
                <span>{t('footer.license')}</span>
              </a>
            </p>
            <div class="flex flex-wrap items-center gap-5 pt-2 font-mono text-[12.5px] font-medium text-[var(--ink)]/82">
              <a
                href={buildPlaygroundPath(locale())}
                class="inline-flex items-center gap-1.5 transition-colors hover:text-[var(--accent)]"
              >
                <span aria-hidden="true" class="i-lucide-sliders-horizontal size-3.5 shrink-0" />
                <TypewriterText
                  text={t('footer.playground')}
                  mode="chars"
                  caret={false}
                  immediate
                  active={entered()}
                  speed={16}
                  delay={240}
                />
              </a>
              <a
                href="https://github.com/subframe7536/maple-font/tree/variable/documentation"
                target="_blank"
                rel="noreferrer"
                class="inline-flex items-center gap-1.5 transition-colors hover:text-[var(--accent)]"
              >
                <span aria-hidden="true" class="i-lucide-book-open size-3.5 shrink-0" />
                <TypewriterText
                  text={t('footer.docs')}
                  mode="chars"
                  caret={false}
                  immediate
                  active={entered()}
                  speed={16}
                  delay={320}
                />
              </a>
              <a
                href="https://github.com/subframe7536/maple-font/releases"
                target="_blank"
                rel="noreferrer"
                class="inline-flex items-center gap-1.5 transition-colors hover:text-[var(--accent)]"
              >
                <span aria-hidden="true" class="i-lucide-tag size-3.5 shrink-0" />
                <TypewriterText
                  text={t('footer.releases')}
                  mode="chars"
                  caret={false}
                  immediate
                  active={entered()}
                  speed={16}
                  delay={400}
                />
              </a>
            </div>
          </div>

          {/* Based on & Inspired by */}
          <div class="space-y-6">
            <div class="space-y-3">
              <p class="font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-[var(--ink)]/80">
                <TypewriterText
                  text={t('footer.basedOn')}
                  mode="chars"
                  immediate
                  active={entered()}
                  speed={24}
                  delay={100}
                />
              </p>
              <ul class="m-0 flex flex-wrap gap-x-4 gap-y-2 p-0 list-none font-mono text-[12px]">
                <li>
                  <a
                    href={FOOTER_BASED_ON.url}
                    target="_blank"
                    rel="noreferrer"
                    class="group inline-flex items-center gap-1 font-medium text-[var(--ink)] underline decoration-[var(--accent)]/70 underline-offset-4 transition-colors hover:(text-[var(--accent)] decoration-[var(--accent)])"
                  >
                    <TypewriterText
                      text={FOOTER_BASED_ON.name}
                      mode="chars"
                      caret={false}
                      immediate
                      active={entered()}
                      speed={14}
                      delay={140}
                    />
                    <span
                      aria-hidden="true"
                      class="i-lucide-arrow-up-right size-3.5 shrink-0 text-[var(--accent)]/80 transition-transform group-hover:(translate-x-0.5 -translate-y-0.5)"
                    />
                  </a>
                </li>
              </ul>
            </div>

            <div class="space-y-3">
              <p class="font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-[var(--ink)]/80">
                <TypewriterText
                  text={t('footer.inspiredBy')}
                  mode="chars"
                  immediate
                  active={entered()}
                  speed={24}
                  delay={160}
                />
              </p>
              <ul class="m-0 flex flex-wrap gap-x-4 gap-y-2 p-0 list-none font-mono text-[12px] font-light text-[var(--muted)]">
                <For each={FOOTER_INSPIRED_BY}>
                  {(item, idx) => (
                    <li>
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noreferrer"
                        class="group inline-flex items-center gap-1 underline decoration-[var(--border)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
                      >
                        <TypewriterText
                          text={item.name}
                          mode="chars"
                          caret={false}
                          immediate
                          active={entered()}
                          speed={14}
                          delay={210 + idx() * 55}
                        />
                        <span
                          aria-hidden="true"
                          class="i-lucide-arrow-up-right size-3.5 shrink-0 text-[var(--subtle)] transition-transform group-hover:(translate-x-0.5 -translate-y-0.5 text-[var(--accent)])"
                        />
                      </a>
                    </li>
                  )}
                </For>
              </ul>
            </div>
          </div>

          {/* Built with */}
          <div class="space-y-3">
            <p class="font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-[var(--ink)]/80">
              <TypewriterText
                text={t('footer.builtWith')}
                mode="chars"
                immediate
                active={entered()}
                speed={24}
                delay={180}
              />
            </p>
            <ul class="m-0 flex flex-wrap gap-x-4 gap-y-2 p-0 list-none font-mono text-[12px] font-light text-[var(--muted)]">
              <For each={FOOTER_BUILT_WITH}>
                {(item, idx) => (
                  <li>
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      class="group inline-flex items-center gap-1 underline decoration-[var(--border)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--sage)])"
                    >
                      <TypewriterText
                        text={item.name}
                        mode="chars"
                        caret={false}
                        immediate
                        active={entered()}
                        speed={14}
                        delay={240 + idx() * 55}
                      />
                      <span
                        aria-hidden="true"
                        class="i-lucide-arrow-up-right size-3.5 shrink-0 text-[var(--subtle)] transition-transform group-hover:(translate-x-0.5 -translate-y-0.5 text-[var(--sage)])"
                      />
                    </a>
                  </li>
                )}
              </For>
            </ul>
          </div>
        </div>
      </div>
    </footer>
  )
}
