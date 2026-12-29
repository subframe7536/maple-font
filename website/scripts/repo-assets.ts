import {
  copyFileSync,
  createReadStream,
  existsSync,
  mkdirSync,
  readdirSync,
  writeFileSync,
} from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin, PreviewServer, ViteDevServer } from 'vite'

export interface SitemapLocale {
  hreflang: string
  slug: string
}

export interface SitemapOptions {
  siteUrl: string
  pages: readonly string[]
  locales: readonly SitemapLocale[]
}

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')
const DOCS_DIR = resolve(REPO_ROOT, 'documentation')

const REPO_STATIC_ASSETS = [
  {
    urlPath: '/OFL.txt',
    source: resolve(REPO_ROOT, 'OFL.txt'),
    dest: 'OFL.txt',
    contentType: 'text/plain; charset=utf-8',
  },
  {
    urlPath: '/og-image.png',
    source: resolve(REPO_ROOT, 'resources', 'header.png'),
    dest: 'og-image.png',
    contentType: 'image/png',
  },
]

function listDocumentationAssets() {
  if (!existsSync(DOCS_DIR)) {
    return []
  }
  return readdirSync(DOCS_DIR)
    .filter((name) => name.endsWith('.md'))
    .sort()
    .map((name) => ({
      urlPath: `/documentation/${name}`,
      source: resolve(DOCS_DIR, name),
      dest: `documentation/${name}`,
      contentType: 'text/markdown; charset=utf-8',
    }))
}

function normalizeBase(raw: string) {
  const value = (raw ?? '/').trim()
  if (!value || value === '/') {
    return '/'
  }
  const withLeading = value.startsWith('/') ? value : `/${value}`
  return withLeading.endsWith('/') ? withLeading : `${withLeading}/`
}

function localizedPath(slug: string, page: string) {
  if (!slug) {
    return page
  }
  return page === '/' ? `/${slug}` : `/${slug}${page}`
}

function buildSitemapXml({ siteUrl, pages, locales }: SitemapOptions) {
  const origin = siteUrl.replace(/\/+$/, '')
  const lines = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
    '        xmlns:xhtml="http://www.w3.org/1999/xhtml">',
  ]

  for (const page of pages) {
    const alternates = locales.map((loc) => ({
      hreflang: loc.hreflang,
      href: `${origin}${localizedPath(loc.slug, page)}`,
    }))
    const defaultHref = `${origin}${page}`

    for (const loc of locales) {
      lines.push('  <url>')
      lines.push(`    <loc>${origin}${localizedPath(loc.slug, page)}</loc>`)
      for (const alt of alternates) {
        lines.push(`    <xhtml:link rel="alternate" hreflang="${alt.hreflang}" href="${alt.href}" />`)
      }
      lines.push(`    <xhtml:link rel="alternate" hreflang="x-default" href="${defaultHref}" />`)
      lines.push('  </url>')
    }
  }

  lines.push('</urlset>', '')
  return lines.join('\n')
}

export function copyRepoStaticAssets(sitemapOptions?: SitemapOptions): Plugin {
  let base = '/'
  let outDir = ''
  const sitemapXml = sitemapOptions ? buildSitemapXml(sitemapOptions) : null
  const getAssets = () => [...REPO_STATIC_ASSETS, ...listDocumentationAssets()]

  const registerMiddleware = (server: ViteDevServer | PreviewServer) => {
    const prefix = base === '/' ? '' : base.slice(0, -1)
    server.middlewares.use((req, res, next) => {
      const pathname = (req.url ?? '').split('?')[0]
      if (sitemapXml && pathname === `${prefix}/sitemap.xml`) {
        res.setHeader('Content-Type', 'application/xml; charset=utf-8')
        res.end(sitemapXml)
        return
      }
      for (const asset of getAssets()) {
        if (pathname === `${prefix}${asset.urlPath}` && existsSync(asset.source)) {
          res.setHeader('Content-Type', asset.contentType)
          createReadStream(asset.source).pipe(res)
          return
        }
      }
      next()
    })
  }

  return {
    name: 'maple-copy-repo-static-assets',
    configResolved(config) {
      base = normalizeBase(config.base)
      outDir = resolve(config.root, config.build.outDir)
    },
    configureServer: registerMiddleware,
    configurePreviewServer: registerMiddleware,
    writeBundle() {
      if (this.environment.name !== 'client') {
        return
      }
      mkdirSync(outDir, { recursive: true })
      for (const asset of getAssets()) {
        if (existsSync(asset.source)) {
          const destPath = resolve(outDir, asset.dest)
          mkdirSync(dirname(destPath), { recursive: true })
          copyFileSync(asset.source, destPath)
        }
      }
      if (sitemapXml) {
        writeFileSync(resolve(outDir, 'sitemap.xml'), sitemapXml, 'utf-8')
      }
    },
  }
}
