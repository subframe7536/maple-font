import { useLocation } from '@solidjs/router'
import type { JSX } from '@solidjs/web'
import { Show, createEffect, createSignal } from 'solid-js'

import { useFontReady } from '../hooks/use-font-ready.tsx'
import { buildLocalePath, useI18n } from '../i18n'
import {
  type SuggestedLocale,
  detectSuggestedLocale,
  readLocalePreference,
  saveLocalePreference,
} from '../lib/locale-pref'

interface SuggestionCopy {
  message: string
  switchLabel: string
  stayLabel: string
}

const SUGGESTION_COPY: Record<SuggestedLocale, SuggestionCopy> = {
  'zh-CN': {
    message: '检测到浏览器语言为简体中文',
    switchLabel: '切换简体中文',
    stayLabel: '保持英文',
  },
  'zh-TW': {
    message: '偵測到瀏覽器語言為繁體中文',
    switchLabel: '切換繁體中文',
    stayLabel: '保持英文',
  },
  ja: {
    message: 'ブラウザの言語は日本語です',
    switchLabel: '日本語に切替',
    stayLabel: '英語のまま',
  },
  ko: {
    message: '브라우저 언어가 한국어입니다',
    switchLabel: '한국어로 전환',
    stayLabel: '영어 유지',
  },
}

const LOCALE_FONT_FAMILY: Record<SuggestedLocale, string> = {
  'zh-CN': '"Maple Mono CJK CN", "PingFang SC", "Microsoft YaHei", monospace',
  'zh-TW': '"Maple Mono CJK TC", "PingFang TC", "Microsoft JhengHei", monospace',
  ja: '"Maple Mono CJK JP", "Hiragino Sans", "Yu Gothic", monospace',
  ko: '"Maple Mono CJK KR", "Apple SD Gothic Neo", "Malgun Gothic", monospace',
}

export function LocaleSuggestionBanner(): JSX.Element {
  const { locale, t } = useI18n()
  const location = useLocation()
  const fontReady = useFontReady()
  const [suggested, setSuggested] = createSignal<SuggestedLocale | null>(null)

  createEffect(
    () => [locale(), fontReady()] as const,
    ([activeLocale, ready]) => {
      if (typeof window === 'undefined' || !ready) {
        return
      }
      if (activeLocale !== 'en' || readLocalePreference() !== null) {
        setSuggested(null)
        return
      }
      setSuggested(detectSuggestedLocale())
    },
  )

  // Close button only dismisses for the current session so the banner shows again on refresh.
  const handleClose = () => {
    setSuggested(null)
  }

  const handleDismiss = () => {
    saveLocalePreference('en')
    setSuggested(null)
  }

  return (
    <Show when={suggested()}>
      {(target) => {
        const copy = () => SUGGESTION_COPY[target()]
        return (
          <aside
            aria-label={copy().message}
            class="fixed right-4 bottom-4 z-40 flex max-w-[min(360px,calc(100vw-2rem))] flex-col gap-3 rounded-lg border border-border-strong bg-surface-elevated/96 p-4 text-ink shadow-pop backdrop-blur-[6px]"
            style={{ '--ff': LOCALE_FONT_FAMILY[target()] }}
          >
            <div class="flex items-start justify-between gap-3">
              <p class="m-0 font-mono text-xs leading-normal text-ink">
                {copy().message}
              </p>
              <button
                type="button"
                aria-label={t('nav.close')}
                onClick={handleClose}
                class="-mt-1 -mr-1 flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-xs text-subtle transition-colors hover:(bg-surface text-ink)"
              >
                <span class="i-lucide-x block text-sm" />
              </button>
            </div>
            <div class="flex items-center gap-2">
              <a
                href={buildLocalePath(target(), location.pathname)}
                lang={target()}
                onClick={() => saveLocalePreference(target())}
                class="pill-primary h-8 flex-1 px-3.5 text-xs whitespace-nowrap"
              >
                {copy().switchLabel}
              </a>
              <button
                type="button"
                onClick={handleDismiss}
                class="pill-secondary h-8 cursor-pointer px-3 text-xs whitespace-nowrap"
              >
                {copy().stayLabel}
              </button>
            </div>
          </aside>
        )
      }}
    </Show>
  )
}
