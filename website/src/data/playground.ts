import type { Locale } from '../i18n'

import code from './playground/code.txt?raw'
import en from './playground/en.md?raw'
import features from './playground/features.txt?raw'
import ja from './playground/ja.md?raw'
import ko from './playground/ko.md?raw'
import math from './playground/math.txt?raw'
import zhCN from './playground/zh-CN.md?raw'
import zhTW from './playground/zh-TW.md?raw'

export const PLAYGROUND_LOCALIZED_SAMPLES: Record<Locale, string> = {
  en: en.trimEnd(),
  'zh-CN': zhCN.trimEnd(),
  'zh-TW': zhTW.trimEnd(),
  ja: ja.trimEnd(),
  ko: ko.trimEnd(),
}

export const PLAYGROUND_TEXT_PRESETS = {
  math: math.trimEnd(),
  code: code.trimEnd(),
  features: features.trimEnd(),
}

export type PlaygroundTextPresetId = 'markdown' | keyof typeof PLAYGROUND_TEXT_PRESETS | 'custom'
