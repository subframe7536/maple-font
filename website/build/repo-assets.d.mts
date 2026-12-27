import type { Plugin } from 'vite'

export interface SitemapLocale {
  hreflang: string
  slug: string
}

export interface SitemapOptions {
  siteUrl: string
  pages: readonly string[]
  locales: readonly SitemapLocale[]
}

export declare function copyRepoStaticAssets(sitemapOptions?: SitemapOptions): Plugin
