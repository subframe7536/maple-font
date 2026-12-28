import type { JSX } from '@solidjs/web'
import { Show } from 'solid-js'

import { MAPLE_WORDMARK_PATH, MAPLE_WORDMARK_VIEWBOX } from '../data/wordmark-path'
import { CURTAIN_EXIT_MS, useFontStatus } from '../hooks/use-font-ready.tsx'
import { useI18n } from '../i18n'

export function FontLoadingCurtain(): JSX.Element {
  const { phase, progress, retry } = useFontStatus()
  const { t } = useI18n()
  return (
    <Show when={phase() !== 'done'}>
      <div
        aria-hidden={phase() === 'failed' ? 'false' : 'true'}
        class={[
          'maple-curtain fixed inset-0 z-50 bg-[var(--bg)] transition-opacity ease-out',
          phase() === 'exiting' ? 'pointer-events-none opacity-0' : 'pointer-events-auto opacity-100',
        ]}
        style={{ 'transition-duration': `${CURTAIN_EXIT_MS}ms` }}
        data-phase={phase()}
      >
        <Show when={phase() === 'failed'}>
          <div class="maple-load-error fixed inset-0 z-1 flex flex-col items-center justify-center gap-6 px-6 text-center text-[var(--ink)]">
            <div role="alert">
              <div class="flex items-center justify-center gap-2.5 text-xl font-semibold">
                <span aria-hidden="true" class="i-lucide-wifi-off shrink-0 text-[var(--accent)]" />
                {t('fontLoadError')}
              </div>
              <p class="mt-2 text-sm leading-relaxed text-[var(--muted)]">{t('fontLoadHint')}</p>
            </div>
            <button
              type="button"
              class="inline-flex cursor-pointer items-center gap-2 rounded-full bg-[var(--ink)] px-6 py-3 text-sm font-medium text-[var(--bg)] hover:opacity-85 focus-visible:(outline-2 outline-offset-4 outline-[var(--accent)])"
              onClick={retry}
            >
              <span aria-hidden="true" class="i-lucide-refresh-cw" />
              {t('playground.retryBtn')}
            </button>
          </div>
        </Show>

        <div aria-hidden="true" class="maple-load-progress pointer-events-none fixed inset-0 flex flex-col items-center justify-center px-6">
          <div class="flex flex-col items-center gap-8">
            <svg
              viewBox={MAPLE_WORDMARK_VIEWBOX}
              class="maple-outline-pulse h-auto w-[min(86vw,680px)] overflow-visible"
            >
              <defs>
                <mask id="maple-loading-hollow-mask">
                  <path
                    d={MAPLE_WORDMARK_PATH}
                    fill="none"
                    stroke="#fff"
                    stroke-width="48"
                    stroke-linejoin="round"
                  />
                  <path d={MAPLE_WORDMARK_PATH} fill="#000" fill-rule="nonzero" />
                </mask>
              </defs>
              <rect
                x="-40"
                y="-40"
                width="5810"
                height="1400"
                fill="var(--ink)"
                mask="url(#maple-loading-hollow-mask)"
              />
            </svg>

            {/* Hairline real-progress bar and larger numeric readout */}
            <div class="flex w-[min(72vw,360px)] flex-col items-center gap-3.5">
              <div class="h-[3px] w-full overflow-hidden rounded-full bg-[var(--border)]">
                <div
                  class="h-full origin-left rounded-full bg-[var(--accent)]"
                  style={{
                    transform: `scaleX(${Math.max(0.015, progress() / 100)})`,
                  }}
                />
              </div>
              <span class="font-mono text-[16px] font-medium tracking-[0.04em] tabular-nums text-[var(--muted)] sm:text-[18px]">
                {progress()}%
              </span>
            </div>
          </div>
        </div>
      </div>
    </Show>
  )
}
