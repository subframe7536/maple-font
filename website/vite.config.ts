import solid from '@solidjs/vite-plugin'
import { fileRouter } from 'solid-file-router/plugin'
import uno from 'unocss/vite'
import { defineConfig, type Plugin } from 'vite'

import unoConfig from './uno.config.ts'

function normalizeBase(raw: string | undefined): string {
  const value = (raw ?? '/').trim()
  if (!value || value === '/') {
    return '/'
  }
  const withLeading = value.startsWith('/') ? value : `/${value}`
  return withLeading.endsWith('/') ? withLeading : `${withLeading}/`
}

function rewritePublicFontUrls(): Plugin {
  let base = '/'
  return {
    name: 'maple-rewrite-public-font-urls',
    enforce: 'pre',
    configResolved(config) {
      base = normalizeBase(config.base)
    },
    transform(code, id) {
      if (base === '/' || !id.endsWith('/src/styles/fonts.css')) {
        return null
      }
      return {
        code: code.replaceAll("url('/fonts/", `url('${base}fonts/`),
        map: null,
      }
    },
  }
}

const LOCALE_ROUTES = [
  '/',
  '/playground',
  '/choose',
  '/en',
  '/en/playground',
  '/en/choose',
  '/zh-cn',
  '/zh-cn/playground',
  '/zh-cn/choose',
  '/zh-tw',
  '/zh-tw/playground',
  '/zh-tw/choose',
  '/ja',
  '/ja/playground',
  '/ja/choose',
  '/ko',
  '/ko/playground',
  '/ko/choose',
]

export default defineConfig({
  plugins: [
    rewritePublicFontUrls(),
    uno(unoConfig),
    solid({
      start: {
        app: 'App.tsx',
        document: 'Document.tsx',
      },
      ssr: true,
    }),
    fileRouter({
      pagesDir: {
        dir: 'src/pages',
        extensions: ['ts', 'tsx'],
      },
      eager: ['/'],
      output: 'routes.d.ts',
      ssg: {
        enable: 'build-only',
        routes: LOCALE_ROUTES,
        crawlLinks: false,
        serverEntry: 'scripts/prerender_server.mjs',
      },
    }),
  ],
  resolve: {
    dedupe: ['solid-js', '@solidjs/web', '@solidjs/router'],
  },
})
