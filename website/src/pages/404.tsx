import { definePage, defineRoute } from 'solid-file-router'

import { SiteFooter } from '../components/SiteFooter'
import { SiteHeader } from '../components/SiteHeader'
import { useSiteTheme } from '../hooks/use-theme.tsx'
import { withBase } from '../lib/base-path'

export const route = defineRoute({
  metadata: {
    title: '404 — Maple Mono',
  },
})

export default definePage(() => {
  const { theme, toggleTheme } = useSiteTheme()

  return (
    <div class="flex min-h-screen flex-col bg-[var(--bg)] text-[var(--ink)]">
      <SiteHeader theme={theme} toggleTheme={toggleTheme} />
      <main class="blueprint-grid flex flex-1 flex-col items-center justify-center px-6 py-24 text-center">
        <p class="font-mono text-[12px] tracking-[0.12em] uppercase text-[var(--accent)]">404</p>
        <h1 class="mt-3 font-mono text-[clamp(2rem,4vw,3rem)] font-medium text-[var(--ink)]">
          Glyph not found.
        </h1>
        <p class="mt-3 max-w-[40ch] text-[15px] text-[var(--muted)]">
          The page you are looking for does not exist or has moved.
        </p>
        <a href={withBase('/')} class="pill-primary mt-8">
          Back to Overview
        </a>
      </main>
      <SiteFooter />
    </div>
  )
})
