import { definePage, defineRoute } from 'solid-file-router'

import { SiteFooter } from '../../components/SiteFooter'
import { SiteHeader } from '../../components/SiteHeader'
import { useSiteTheme } from '../../hooks/use-theme.tsx'
import { buildHomePath, useI18n } from '../../i18n'
import { withBase } from '../../lib/base-path'

export const route = defineRoute({
  matchFilters: {
    lang: /^(en|zh-cn|zh-tw|ja|ko)$/i,
  },
  metadata: {
    title: 'Choose Edition — Maple Mono',
  },
})

export default definePage(() => {
  const { locale, t } = useI18n()
  const { theme, toggleTheme } = useSiteTheme()

  return (
    <div class="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <SiteHeader theme={theme} toggleTheme={toggleTheme} />
      <main class="py-24 sm:py-32">
        <div class="section-shell max-w-[680px] space-y-6">
          <p class="section-eyebrow">
            <span class="size-1.5 rounded-full bg-[var(--accent)]" />
            <span>Placeholder</span>
          </p>
          <h1 class="section-title">Choose the Right Maple Mono</h1>
          <p class="section-copy max-w-[56ch] font-light">
            Interactive download helper coming soon. In the meantime, copy the AI prompt from the
            Presets section or read the guide at{' '}
            <a
              href={withBase('/custom.md')}
              class="underline decoration-[var(--accent)] underline-offset-4 text-[var(--ink)]"
            >
              /custom.md
            </a>
            .
          </p>
          <div class="pt-4">
            <a href={buildHomePath(locale())} class="pill-secondary">
              <span class="i-lucide-arrow-left text-[14px]" />
              <span>{t('playground.backHome')}</span>
            </a>
          </div>
        </div>
      </main>
      <SiteFooter />
    </div>
  )
})
