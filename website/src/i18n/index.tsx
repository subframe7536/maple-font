import * as i18n from '@solid-primitives/i18n'
import { useLocation } from '@solidjs/router'
import type { JSX } from '@solidjs/web'
import { Loading, createContext, createEffect, createMemo, useContext } from 'solid-js'

import { stripBase, withBase } from '../lib/base-path'
import type { RawDictionary } from './en'

export type Locale = 'en' | 'zh-CN' | 'zh-TW' | 'ja' | 'ko'
export type LocaleSlug = 'en' | 'zh-cn' | 'zh-tw' | 'ja' | 'ko'

export interface LocaleOption {
  code: Locale
  slug: LocaleSlug
  short: string
  label: string
}

export const LOCALE_OPTIONS: readonly LocaleOption[] = [
  { code: 'en', slug: 'en', short: 'EN', label: 'English' },
  { code: 'zh-CN', slug: 'zh-cn', short: '简', label: '简体中文' },
  { code: 'zh-TW', slug: 'zh-tw', short: '繁', label: '繁體中文' },
  { code: 'ja', slug: 'ja', short: '日', label: '日本語' },
  { code: 'ko', slug: 'ko', short: '한', label: '한국어' },
]

const SLUG_TO_LOCALE: Record<string, Locale> = {
  en: 'en',
  'zh-cn': 'zh-CN',
  'zh-tw': 'zh-TW',
  ja: 'ja',
  ko: 'ko',
}

const LOCALE_TO_SLUG: Record<Locale, LocaleSlug> = {
  en: 'en',
  'zh-CN': 'zh-cn',
  'zh-TW': 'zh-tw',
  ja: 'ja',
  ko: 'ko',
}

type FlatDictionary = i18n.Flatten<RawDictionary>

const DICT_LOADERS: Record<Locale, () => Promise<{ dict: RawDictionary }>> = {
  en: () => import('./en'),
  'zh-CN': () => import('./zh-CN'),
  'zh-TW': () => import('./zh-TW'),
  ja: () => import('./ja'),
  ko: () => import('./ko'),
}

const DICT_CACHE = new Map<Locale, FlatDictionary>()

async function fetchDictionary(locale: Locale): Promise<FlatDictionary> {
  const cached = DICT_CACHE.get(locale)
  if (cached) {
    return cached
  }
  const mod = await DICT_LOADERS[locale]()
  const flattened = i18n.flatten(mod.dict)
  DICT_CACHE.set(locale, flattened)
  return flattened
}

export function resolveLocaleFromPathname(pathname: string): Locale {
  const normalized = stripBase(pathname)
  const firstSegment = (normalized.split('/')[1] ?? '').toLowerCase()
  return SLUG_TO_LOCALE[firstSegment] ?? 'en'
}

export function stripLocalePrefix(pathname: string): string {
  const normalized = stripBase(pathname)
  const parts = normalized.split('/')
  const first = (parts[1] ?? '').toLowerCase()
  if (first in SLUG_TO_LOCALE) {
    const rest = `/${parts.slice(2).join('/')}`
    return rest === '/' ? '/' : rest.replace(/\/+$/, '')
  }
  return normalized === '/' ? '/' : normalized.replace(/\/+$/, '')
}

export function buildLocalePath(locale: Locale, currentPathname: string): string {
  const appPath = stripLocalePrefix(currentPathname)
  if (locale === 'en') {
    return withBase(appPath)
  }
  const slug = LOCALE_TO_SLUG[locale]
  return withBase(appPath === '/' ? `/${slug}` : `/${slug}${appPath}`)
}

export function buildHomePath(locale: Locale): string {
  return withBase(locale === 'en' ? '/' : `/${LOCALE_TO_SLUG[locale]}`)
}

export function buildPlaygroundPath(locale: Locale): string {
  return withBase(locale === 'en' ? '/playground' : `/${LOCALE_TO_SLUG[locale]}/playground`)
}

export function buildDownloadPath(locale: Locale): string {
  return withBase(locale === 'en' ? '/download' : `/${LOCALE_TO_SLUG[locale]}/download`)
}

export function buildChoosePath(locale: Locale): string {
  return withBase(locale === 'en' ? '/choose' : `/${LOCALE_TO_SLUG[locale]}/choose`)
}

interface I18nContextValue {
  locale: () => Locale
  t: i18n.Translator<i18n.Flatten<RawDictionary>>
}

const I18nContext = createContext<I18nContextValue>()

export function getCjkStylesheetHref(locale: Locale): string | null {
  if (locale === 'en') {
    return null
  }
  return withBase(`/fonts/cjk-${LOCALE_TO_SLUG[locale]}.css`)
}

export function I18nProvider(props: { children?: JSX.Element }): JSX.Element {
  const location = useLocation()
  const locale = createMemo<Locale>(() => resolveLocaleFromPathname(location.pathname))

  createEffect(
    () => locale(),
    (active) => {
      if (typeof document !== 'undefined') {
        document.documentElement.lang = active
      }
    },
  )

  const dict = createMemo(() => {
    const active = locale()
    return DICT_CACHE.get(active) ?? fetchDictionary(active)
  })
  const t = i18n.translator(dict)

  return (
    <I18nContext value={{ locale, t }}>
      <Loading fallback={null}>{props.children}</Loading>
    </I18nContext>
  )
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext)
}
