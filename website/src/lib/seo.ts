export const SITE_URL = 'https://font.subf.dev'

export const OG_IMAGE_URL = `${SITE_URL}/og-image.png`
export const OG_IMAGE_WIDTH = '1200'
export const OG_IMAGE_HEIGHT = '630'
export const OG_IMAGE_ALT =
  'Maple Mono — Open-source rounded variable monospace font with smart ligatures, cursive italics, Nerd Font icons, and 2:1 CJK alignment'

export const SITE_TITLE = 'Maple Mono — Smooth your agent flow'

export const SITE_DESCRIPTION =
  'Open-source rounded variable monospace font with smart ligatures, infinite arrows, Nerd Font icons, and strict 2:1 CJK alignment.'

export const HREFLANG_LINKS = [
  { hreflang: 'en', path: '/' },
  { hreflang: 'zh-CN', path: '/zh-cn' },
  { hreflang: 'zh-TW', path: '/zh-tw' },
  { hreflang: 'ja', path: '/ja' },
  { hreflang: 'ko', path: '/ko' },
  { hreflang: 'x-default', path: '/' },
] as const

export function buildSoftwareApplicationJsonLd(): string {
  return JSON.stringify({
    '@context': 'https://schema.org',
    '@type': 'SoftwareApplication',
    name: 'Maple Mono',
    alternateName: 'maple-font',
    applicationCategory: 'DesignApplication',
    operatingSystem: 'Windows, macOS, Linux, Web',
    description: SITE_DESCRIPTION,
    url: `${SITE_URL}/`,
    image: OG_IMAGE_URL,
    downloadUrl: 'https://github.com/subframe7536/maple-font/releases',
    license: `${SITE_URL}/OFL.txt`,
    isAccessibleForFree: true,
    inLanguage: ['en', 'zh-CN', 'zh-TW', 'ja', 'ko'],
    offers: {
      '@type': 'Offer',
      price: '0',
      priceCurrency: 'USD',
    },
    author: {
      '@type': 'Person',
      name: 'subframe7536',
      url: 'https://github.com/subframe7536',
    },
    sameAs: [
      'https://github.com/subframe7536/maple-font',
      `${SITE_URL}/playground`,
    ],
  })
}
