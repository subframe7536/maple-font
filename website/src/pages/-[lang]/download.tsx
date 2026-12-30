import { definePage, defineRoute } from 'solid-file-router'

import { DownloadView } from '../../components/choose/DownloadView'
import { SiteHeader } from '../../components/SiteHeader'
import { useSiteTheme } from '../../hooks/use-theme.tsx'

export const route = defineRoute({
  matchFilters: {
    lang: /^(en|zh-cn|zh-tw|ja|ko)$/i,
  },
  metadata: {
    title: 'Download — Maple Mono',
  },
})

export default definePage(() => {
  const { theme, toggleTheme } = useSiteTheme()

  return (
    <div class="min-h-screen bg-bg text-ink">
      <SiteHeader theme={theme()} toggleTheme={toggleTheme} isSubpage />
      <main>
        <DownloadView />
      </main>
    </div>
  )
})
