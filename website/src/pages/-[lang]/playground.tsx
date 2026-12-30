import { definePage, defineRoute } from 'solid-file-router'

import { PlaygroundView } from '../../components/PlaygroundView'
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
    <div class="fixed inset-0 flex flex-col overflow-hidden bg-bg text-ink">
      <SiteHeader theme={theme()} toggleTheme={toggleTheme} isPlayground />
      <main class="min-h-0 flex-1 overflow-hidden">
        <PlaygroundView />
      </main>
    </div>
  )
})
