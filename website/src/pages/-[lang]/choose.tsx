import { definePage, defineRoute } from 'solid-file-router'

import { ChooseView } from '../../components/choose/ChooseView'
import { SiteFooter } from '../../components/SiteFooter'
import { SiteHeader } from '../../components/SiteHeader'
import { useSiteTheme } from '../../hooks/use-theme.tsx'

export const route = defineRoute({
  matchFilters: {
    lang: /^(en|zh-cn|zh-tw|ja|ko)$/i,
  },
  metadata: {
    title: 'Choose Edition — Maple Mono',
  },
})

export default definePage(() => {
  const { theme, toggleTheme } = useSiteTheme()

  return (
    <div class="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <SiteHeader theme={theme()} toggleTheme={toggleTheme} isSubpage />
      <main>
        <ChooseView />
      </main>
      <SiteFooter />
    </div>
  )
})
