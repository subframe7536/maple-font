import solid from '@solidjs/vite-plugin'
import { fileRouter } from 'solid-file-router/plugin'
import uno from 'unocss/vite'
import { defineConfig, type Plugin } from 'vite'

import { copyRepoStaticAssets } from './build/repo-assets.mjs'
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

const SITE_URL = 'https://font.subf.dev'

const PAGES = ['/', '/playground', '/choose'] as const

const SITEMAP_LOCALES = [
  { hreflang: 'en', slug: '' },
  { hreflang: 'zh-CN', slug: 'zh-cn' },
  { hreflang: 'zh-TW', slug: 'zh-tw' },
  { hreflang: 'ja', slug: 'ja' },
  { hreflang: 'ko', slug: 'ko' },
] as const

const LOCALE_ROUTES = [
  ...PAGES,
  ...['en', 'zh-cn', 'zh-tw', 'ja', 'ko'].flatMap((slug) =>
    PAGES.map((page) => (page === '/' ? `/${slug}` : `/${slug}${page}`)),
  ),
]

export default defineConfig({
  plugins: [
    rewritePublicFontUrls(),
    copyRepoStaticAssets({
      siteUrl: SITE_URL,
      pages: PAGES,
      locales: SITEMAP_LOCALES,
    }),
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
  build: {
    target: ['chrome79', 'edge79', 'firefox79', 'safari14'],
  },
  worker: {
    format: 'iife',
  },
  resolve: {
    dedupe: ['solid-js', '@solidjs/web', '@solidjs/router'],
  },
})
