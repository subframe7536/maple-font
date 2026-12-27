import solid from '@solidjs/vite-plugin'
import { fileRouter } from 'solid-file-router/plugin'
import uno from 'unocss/vite'
import { defineConfig } from 'vite'

import unoConfig from './uno.config.ts'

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
      },
    }),
  ],
  resolve: {
    dedupe: ['solid-js', '@solidjs/web', '@solidjs/router'],
  },
})
