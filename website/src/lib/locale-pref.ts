import type { Locale } from '../i18n'

export const LOCALE_PREF_KEY = 'maple-locale-pref'

export type SuggestedLocale = Exclude<Locale, 'en'>

const VALID_LOCALES = new Set<string>(['en', 'zh-CN', 'zh-TW', 'ja', 'ko'])

export function readLocalePreference(): Locale | null {
  if (typeof window === 'undefined') {
    return null
  }
  try {
    const raw = window.localStorage.getItem(LOCALE_PREF_KEY)
    return raw && VALID_LOCALES.has(raw) ? (raw as Locale) : null
  } catch {
    return null
  }
}

export function saveLocalePreference(locale: Locale): void {
  if (typeof window === 'undefined') {
    return
  }
  try {
    window.localStorage.setItem(LOCALE_PREF_KEY, locale)
  } catch {
    // Ignore storage errors (private mode / blocked storage).
  }
}

export function detectSuggestedLocale(): SuggestedLocale | null {
  if (typeof navigator === 'undefined') {
    return null
  }
  const candidates =
    Array.isArray(navigator.languages) && navigator.languages.length > 0
      ? navigator.languages
      : navigator.language
        ? [navigator.language]
        : []

  for (const raw of candidates) {
    const tag = raw.toLowerCase()
    if (tag.startsWith('en')) {
      return null
    }
    if (
      tag === 'zh-tw' ||
      tag === 'zh-hk' ||
      tag === 'zh-mo' ||
      tag.startsWith('zh-hant')
    ) {
      return 'zh-TW'
    }
    if (tag.startsWith('zh')) {
      return 'zh-CN'
    }
    if (tag.startsWith('ja')) {
      return 'ja'
    }
    if (tag.startsWith('ko')) {
      return 'ko'
    }
  }
  return null
}
