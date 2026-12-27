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
  const { locale } = useI18n()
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
            class="fixed right-4 bottom-4 z-40 flex max-w-[min(360px,calc(100vw-2rem))] flex-col gap-3 rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface-elevated)]/96 p-4 text-[var(--ink)] shadow-[0_12px_32px_rgba(0,0,0,0.18)] backdrop-blur-[6px]"
            style={{ 'font-family': LOCALE_FONT_FAMILY[target()] }}
          >
            <div class="flex items-start justify-between gap-3">
              <p class="m-0 font-mono text-[12.5px] leading-[1.5] text-[var(--ink)]">
                {copy().message}
              </p>
              <button
                type="button"
                aria-label={copy().stayLabel}
                onClick={handleDismiss}
                class="-mt-1 -mr-1 flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-[6px] text-[var(--subtle)] transition-colors hover:(bg-[var(--surface)] text-[var(--ink)])"
              >
                <span class="i-lucide-x block size-3.5" />
              </button>
            </div>
            <div class="flex items-center gap-2">
              <a
                href={buildLocalePath(target(), location.pathname)}
                lang={target()}
                onClick={() => saveLocalePreference(target())}
                class="inline-flex h-8 flex-1 items-center justify-center rounded-full border border-[var(--cta-border)] bg-[var(--cta-bg)] px-3.5 font-mono text-[12px] font-semibold text-[var(--cta-ink)] transition-opacity hover:opacity-90 whitespace-nowrap"
              >
                {copy().switchLabel}
              </a>
              <button
                type="button"
                onClick={handleDismiss}
                class="inline-flex h-8 cursor-pointer items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/80 px-3 font-mono text-[12px] text-[var(--muted)] transition-colors hover:(bg-[var(--surface)] text-[var(--ink)]) whitespace-nowrap"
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
