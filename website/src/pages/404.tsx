import { definePage, defineRoute } from 'solid-file-router'

import { SiteFooter } from '../components/SiteFooter'
import { SiteHeader } from '../components/SiteHeader'
import { useSiteTheme } from '../hooks/use-theme.tsx'
import { buildHomePath, useI18n } from '../i18n'

export const route = defineRoute({
  metadata: {
    title: '404 — Maple Mono',
  },
})

export default definePage(() => {
  const { theme, toggleTheme } = useSiteTheme()
  const { locale, t } = useI18n()

  return (
    <div class="flex min-h-screen flex-col bg-bg text-ink">
      <SiteHeader theme={theme()} toggleTheme={toggleTheme} isSubpage />
      <main class="flex flex-1 flex-col items-center justify-center px-6 py-24 text-center">
        <p class="font-mono text-xs tracking-widest uppercase text-accent-ink">404</p>
        <h1 class="mt-3 font-mono text-[clamp(2rem,4vw,3rem)] font-medium text-ink">
          {t('notFound.title')}
        </h1>
        <p class="mt-3 max-w-[40ch] text-base text-muted">
          {t('notFound.description')}
        </p>
        <a href={buildHomePath(locale())} class="pill-primary mt-8">
          {t('notFound.back')}
        </a>
      </main>
      <SiteFooter />
    </div>
  )
})
