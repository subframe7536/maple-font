import type { JSX } from '@solidjs/web'
import { Match, Switch, createMemo } from 'solid-js'

import { useFontStatus } from '../hooks/use-font-ready.tsx'
import { useI18n } from '../i18n'
import { formatFileSize } from '../lib/release-matrix'
import { DialogContent, DialogRoot } from './ui'

const DIALOG_BTN_BASE =
  'inline-flex h-8.5 cursor-pointer items-center justify-center rounded-full border px-4 font-mono text-[12px] font-medium transition-colors focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2)'
const DIALOG_BTN_SECONDARY =
  `${DIALOG_BTN_BASE} border-[var(--pill-active-border)] bg-[var(--pill-active-bg)]/55 text-[var(--ink)] hover:(border-[var(--ink)]/35 bg-[var(--pill-active-bg)])`
const DIALOG_BTN_PRIMARY =
  `${DIALOG_BTN_BASE} border-[var(--accent)]/55 bg-[var(--accent-soft)] text-[var(--accent)] hover:(border-[var(--accent)] bg-[var(--accent)]/26)`

const CJK_DIALOG_CHAIN: Record<string, string> = {
  'zh-CN': '"Maple Mono CJK CN", "Maple Mono CJK Subset"',
  'zh-TW': '"Maple Mono CJK TC", "Maple Mono CJK Subset"',
  ja: '"Maple Mono CJK JP", "Maple Mono CJK Subset"',
  ko: '"Maple Mono CJK KR", "Maple Mono CJK Subset"',
}

export function CjkFontDialog(): JSX.Element {
  const { locale, t } = useI18n()
  const {
    cjkPhase,
    cjkProgress,
    cjkPromptOpen,
    confirmCjkLoad,
    dismissCjkPrompt,
    cancelCjkLoad,
  } = useFontStatus()

  const progressBytesLabel = createMemo(() => {
    const p = cjkProgress()
    const loaded = formatFileSize(p.loadedBytes) ?? '0 B'
    if (p.totalBytes > 0) {
      const total = formatFileSize(p.totalBytes) ?? ''
      return `${loaded} / ${total}`
    }
    return loaded
  })

  return (
    <DialogRoot
      open={cjkPromptOpen()}
      onOpenChange={(open) => {
        if (!open) {
          dismissCjkPrompt()
        }
      }}
    >
      <DialogContent
        title={t('cjkPrompt.title')}
        size="menu"
        style={
          CJK_DIALOG_CHAIN[locale()]
            ? {
                '--font-cjk-chain': CJK_DIALOG_CHAIN[locale()],
                'font-family': `"Maple Mono VF", ${CJK_DIALOG_CHAIN[locale()]}, monospace`,
              }
            : undefined
        }
      >
        <Switch>
          <Match when={cjkPhase() === 'loading'}>
            <div class="space-y-4">
              <div class="space-y-2">
                <div class="h-2 w-full overflow-hidden rounded-full bg-[var(--border)]">
                  <div
                    class="h-full origin-left rounded-full bg-[var(--accent)] transition-transform duration-100 ease-out"
                    style={{
                      transform: `scaleX(${Math.max(0.01, cjkProgress().percent / 100)})`,
                    }}
                  />
                </div>
                <div class="flex items-center justify-between font-mono text-[11.5px] tabular-nums text-[var(--muted)]">
                  <span>{cjkProgress().percent}%</span>
                  <span>{progressBytesLabel()}</span>
                </div>
              </div>
              <div class="flex justify-end">
                <button
                  type="button"
                  onClick={cancelCjkLoad}
                  class={DIALOG_BTN_SECONDARY}
                >
                  {t('playground.cancelBtn')}
                </button>
              </div>
            </div>
          </Match>

          <Match when={cjkPhase() === 'failed'}>
            <div class="space-y-4">
              <p class="m-0 rounded-md border border-red-500/35 bg-red-500/10 px-3 py-2 font-mono text-[12px] text-red-600 dark:text-red-400">
                {t('cjkPrompt.failed')}
              </p>
              <div class="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={dismissCjkPrompt}
                  class={DIALOG_BTN_SECONDARY}
                >
                  {t('cjkPrompt.skip')}
                </button>
                <button
                  type="button"
                  onClick={confirmCjkLoad}
                  class={DIALOG_BTN_PRIMARY}
                >
                  {t('cjkPrompt.retry')}
                </button>
              </div>
            </div>
          </Match>

          <Match when={true}>
            <div class="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={dismissCjkPrompt}
                class={DIALOG_BTN_SECONDARY}
              >
                {t('cjkPrompt.skip')}
              </button>
              <button
                type="button"
                onClick={confirmCjkLoad}
                class={DIALOG_BTN_PRIMARY}
              >
                {t('cjkPrompt.load')}
              </button>
            </div>
          </Match>
        </Switch>
      </DialogContent>
    </DialogRoot>
  )
}
