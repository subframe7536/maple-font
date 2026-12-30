import type { JSX } from '@solidjs/web'
import { defineRoute } from 'solid-file-router'

import { FontLoadingCurtain } from '../components/FontLoadingCurtain'
import { LocaleSuggestionBanner } from '../components/LocaleSuggestionBanner'
import { TooltipProvider } from '../components/ui'
import { FontStatusProvider, useFontStatus } from '../hooks/use-font-ready.tsx'
import { ThemeProvider } from '../hooks/use-theme.tsx'
import { I18nProvider } from '../i18n'
import {
  OG_IMAGE_ALT,
  OG_IMAGE_HEIGHT,
  OG_IMAGE_URL,
  OG_IMAGE_WIDTH,
  SITE_DESCRIPTION,
  SITE_TITLE,
} from '../lib/seo'

function AppShell(props: { children?: JSX.Element }): JSX.Element {
  const { ready, localeCurtain } = useFontStatus()
  const interactive = () =>
    ready() && localeCurtain() !== 'loading' && localeCurtain() !== 'failed'

  return (
    <>
      <FontLoadingCurtain />
      <div class="maple-page-reveal" data-ready={ready()} inert={!interactive()}>
        {props.children}
      </div>
      <LocaleSuggestionBanner />
    </>
  )
}

export const route = defineRoute({
  metadata: {
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    meta: [
      { property: 'og:type', content: 'website' },
      { property: 'og:site_name', content: 'Maple Mono' },
      { property: 'og:title', content: SITE_TITLE },
      { property: 'og:description', content: SITE_DESCRIPTION },
      { property: 'og:image', content: OG_IMAGE_URL },
      { property: 'og:image:width', content: OG_IMAGE_WIDTH },
      { property: 'og:image:height', content: OG_IMAGE_HEIGHT },
      { property: 'og:image:alt', content: OG_IMAGE_ALT },
      { name: 'twitter:card', content: 'summary_large_image' },
      { name: 'twitter:title', content: SITE_TITLE },
      { name: 'twitter:description', content: SITE_DESCRIPTION },
      { name: 'twitter:image', content: OG_IMAGE_URL },
      { name: 'twitter:image:alt', content: OG_IMAGE_ALT },
    ],
  },
})

export default function AppLayout(props: { children?: JSX.Element }): JSX.Element {
  return (
    <ThemeProvider>
      <I18nProvider>
        <FontStatusProvider>
          <TooltipProvider>
            <AppShell>{props.children}</AppShell>
          </TooltipProvider>
        </FontStatusProvider>
      </I18nProvider>
    </ThemeProvider>
  )
}
