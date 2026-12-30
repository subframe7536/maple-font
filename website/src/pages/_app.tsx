import { useLocation } from '@solidjs/router'
import type { JSX } from '@solidjs/web'
import { createEffect } from 'solid-js'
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
  const location = useLocation()
  let routeContainerEl: HTMLDivElement | undefined
  let prevPathname: string | null = null
  const interactive = () =>
    ready() && localeCurtain() !== 'loading' && localeCurtain() !== 'failed'

  // Animate only <main> on real route changes so the sticky header never flickers.
  createEffect(
    () => ({ path: location.pathname, isReady: ready() }),
    ({ path, isReady }) => {
      if (typeof window === 'undefined' || !routeContainerEl || !isReady) {
        return
      }
      if (prevPathname === null) {
        prevPathname = path
        return
      }
      if (prevPathname === path) {
        return
      }
      const from = prevPathname
      prevPathname = path
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        return
      }
      const target = routeContainerEl.querySelector('main')
      if (!target) {
        return
      }
      const strip = (p: string) => p.replace(/\/+$/, '') || '/'
      const isEnteringChoose = strip(path).endsWith('/choose') && strip(from).endsWith('/download')
      const isReturningDownload = strip(path).endsWith('/download') && strip(from).endsWith('/choose')
      const fromTransform = isEnteringChoose
        ? 'translateX(14px)'
        : isReturningDownload
          ? 'translateX(-14px)'
          : 'translateY(6px)'
      target.animate(
        [
          { opacity: 0.45, transform: fromTransform },
          { opacity: 1, transform: 'translate3d(0, 0, 0)' },
        ],
        {
          duration: 200,
          easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
        },
      )
    },
  )

  return (
    <>
      <FontLoadingCurtain />
      <div class="maple-page-reveal" data-ready={ready()} inert={!interactive()}>
        <div ref={routeContainerEl}>{props.children}</div>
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
