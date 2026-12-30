import type { CjkLocale, FontWidth } from '../../data/features'

export type ChooseStepId = 'welcome' | 'format' | 'style' | 'width' | 'language' | 'icons' | 'get'
export type PreviewMode = 'agent' | 'markdown' | 'code' | 'terminal'
export type GetTab = 'download' | 'package' | 'apps' | 'manual'

export const STEPS: readonly ChooseStepId[] = [
  'welcome',
  'format',
  'style',
  'width',
  'language',
  'icons',
  'get',
]

export const WIDTH_ITEMS: readonly { id: FontWidth; units: number; emRatio: number }[] = [
  { id: 'default', units: 600, emRatio: 0.6 },
  { id: 'narrow', units: 550, emRatio: 0.55 },
  { id: 'slim', units: 500, emRatio: 0.5 },
]

export const LANGUAGE_ITEMS: readonly { id: CjkLocale; label: string; sample: string; code: string }[] = [
  { id: 'none', label: 'Latin Only', sample: 'Hello, Maple Mono! => 0123', code: 'EN' },
  { id: 'cn', label: '简体中文', sample: '你好，世界！2:1 对齐', code: 'CN' },
  { id: 'tc', label: '繁體中文', sample: '你好，世界！2:1 對齊', code: 'TC' },
  { id: 'jp', label: '日本語', sample: 'こんにちは世界！2:1 整列', code: 'JP' },
  { id: 'kr', label: '한국어', sample: '안녕하세요! 2:1 정렬', code: 'KR' },
]

export const WIDTH_SAMPLE_LINE =
  'export const render = (msg: string) => msg.trim().length > 0 ? msg : "ready => 0xA12";'
