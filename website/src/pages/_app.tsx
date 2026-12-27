import type { JSX } from '@solidjs/web'
import { defineRoute } from 'solid-file-router'

import { FontLoadingCurtain } from '../components/FontLoadingCurtain'
import { FontStatusProvider, useFontStatus } from '../hooks/use-font-ready.tsx'
import { ThemeProvider } from '../hooks/use-theme.tsx'
import { I18nProvider } from '../i18n'

function AppShell(props: { children?: JSX.Element }): JSX.Element {
  const { ready } = useFontStatus()

  return (
    <>
      <FontLoadingCurtain />
      <div class="maple-page-reveal" data-ready={ready() ? 'true' : 'false'}>
        {props.children}
      </div>
    </>
  )
}

export const route = defineRoute({
  metadata: {
    title: 'Maple Mono — Smooth your agent flow',
    description:
      'Open-source rounded variable monospace font with smart ligatures, infinite arrows, Nerd Font icons, and strict 2:1 CJK alignment.',
  },
})

export default function AppLayout(props: { children?: JSX.Element }): JSX.Element {
  return (
    <ThemeProvider>
      <I18nProvider>
        <FontStatusProvider>
          <AppShell>{props.children}</AppShell>
        </FontStatusProvider>
      </I18nProvider>
    </ThemeProvider>
  )
}
