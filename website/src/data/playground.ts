import type { Locale } from '../i18n'

import code from './playground/code.txt?raw'
import features from './playground/features.txt?raw'
import math from './playground/math.txt?raw'

const markdownLoaders: Record<Locale, () => Promise<{ default: string }>> = {
  en: () => import('./playground/en.md?raw'),
  'zh-CN': () => import('./playground/zh-CN.md?raw'),
  'zh-TW': () => import('./playground/zh-TW.md?raw'),
  ja: () => import('./playground/ja.md?raw'),
  ko: () => import('./playground/ko.md?raw'),
}

export async function loadPlaygroundMarkdown(locale: Locale): Promise<string> {
  const { default: text } = await markdownLoaders[locale]()
  return text.trimEnd()
}

export const PLAYGROUND_TEXT_PRESETS = {
  math: math.trimEnd(),
  code: code.trimEnd(),
  features: features.trimEnd(),
}

export type PlaygroundTextPresetId = 'markdown' | keyof typeof PLAYGROUND_TEXT_PRESETS | 'custom'
