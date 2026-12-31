import solid from '@solidjs/vite-plugin'
import { fileRouter } from 'solid-file-router/plugin'
import uno from 'unocss/vite'
import { defineConfig } from 'vite'

import { copyRepoStaticAssets } from './scripts/repo-assets.ts'
import unoConfig from './uno.config.ts'

const SITE_URL = 'https://font.subf.dev'

const PAGES = ['/', '/playground', '/download', '/choose'] as const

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
        integrations: [
          {
            name: 'trailing-slash-index',
            // GitHub Pages serves /route from route.html, but /route/ needs route/index.html.
            teardown(context) {
              for (const page of context.pages) {
                if (
                  !page.emitted ||
                  !page.filename.endsWith('.html') ||
                  page.filename === 'index.html' ||
                  page.filename.endsWith('/index.html') ||
                  page.filename === '404.html'
                ) {
                  continue
                }
                context.emitFile({
                  filename: `${page.filename.slice(0, -'.html'.length)}/index.html`,
                  contents: page.html,
                })
              }
            },
          },
        ],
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
