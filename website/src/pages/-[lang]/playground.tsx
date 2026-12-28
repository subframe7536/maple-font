import { definePage, defineRoute } from 'solid-file-router'

import { PlaygroundView } from '../../components/PlaygroundView'
import { SiteFooter } from '../../components/SiteFooter'
import { SiteHeader } from '../../components/SiteHeader'
import { useSiteTheme } from '../../hooks/use-theme.tsx'

export const route = defineRoute({
  matchFilters: {
    lang: /^(en|zh-cn|zh-tw|ja|ko)$/i,
  },
  metadata: {
    title: 'Playground — Maple Mono',
  },
})

export default definePage(() => {
  const { theme, toggleTheme } = useSiteTheme()

  return (
    <div class="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <SiteHeader theme={theme()} toggleTheme={toggleTheme} isPlayground />
      <main>
        <PlaygroundView />
      </main>
      <div class="lg:hidden">
        <SiteFooter />
      </div>
    </div>
  )
})
