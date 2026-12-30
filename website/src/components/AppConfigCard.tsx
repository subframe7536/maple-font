import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import {
  type AppConfigTarget,
  buildAppConfigSnippets,
  buildVerificationText,
} from '../data/install-recipes'
import { useI18n } from '../i18n'
import type { UnifiedFontConfig } from '../lib/font-config'
import { resolveExactFamilyName } from '../lib/release-matrix'
import { widthFontFamily } from '../data/features'
import { PillTab, PillTabsList, TabsPanel, TabsRoot } from './ui'

export interface AppConfigCardProps {
  config: UnifiedFontConfig
  class?: string
}

const CJK_PREVIEW_FALLBACK: Record<string, string> = {
  cn: '"Maple Mono CJK CN", "Maple Mono CJK Subset"',
  tc: '"Maple Mono CJK TC", "Maple Mono CJK Subset"',
  jp: '"Maple Mono CJK JP", "Maple Mono CJK Subset"',
  kr: '"Maple Mono CJK KR", "Maple Mono CJK Subset"',
}

export function AppConfigCard(props: AppConfigCardProps): JSX.Element {
  const { t } = useI18n()
  const [activeApp, setActiveApp] = createSignal<AppConfigTarget>('vscode')
  const [copiedKey, setCopiedKey] = createSignal<string | null>(null)

  const snippets = createMemo(() => buildAppConfigSnippets(props.config))
  const verifyText = createMemo(() => buildVerificationText(props.config))
  const familyName = createMemo(() =>
    resolveExactFamilyName({
      baseFamily: props.config.build.familyName,
      style: props.config.selection.style,
      ligature: props.config.selection.ligature,
      width: props.config.selection.width,
      nerdFont: props.config.selection.nerdFont,
      cjk: props.config.selection.cjk,
    }),
  )

  const verifyFontFamily = createMemo(() => {
    const cfg = props.config
    const base = widthFontFamily(cfg.selection.width)
    const cjk = CJK_PREVIEW_FALLBACK[cfg.selection.cjk]
    const nf =
      cfg.selection.nerdFont !== 'none'
        ? '"Maple Preview NF", '
        : ''
    return cjk ? `${nf}${cjk}, ${base}` : `${nf}${base}`
  })

  const copy = async (key: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value)
      setCopiedKey(key)
      window.setTimeout(() => {
        setCopiedKey((curr) => (curr === key ? null : curr))
      }, 1600)
    } catch {
      // Ignore clipboard failures.
    }
  }

  return (
    <div class={['space-y-6', props.class]}>
      {/* Family name quick copy bar */}
      <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-bg/70 px-4 py-3">
        <div class="min-w-0">
          <span class="block font-mono text-xs uppercase tracking-wider text-subtle">
            {t('choose.familyNameLabel')}
          </span>
          <code class="font-mono text-sm font-semibold text-ink">{familyName()}</code>
        </div>
        <button
          type="button"
          onClick={() => copy('family', familyName())}
          class="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-full border border-border-strong bg-surface-elevated px-3 font-mono text-xs text-ink transition-colors hover:border-ink/40"
        >
          <span
            class={
              copiedKey() === 'family'
                ? 'i-lucide-check text-sm text-accent-alt'
                : 'i-lucide-copy text-sm'
            }
          />
          <span>{copiedKey() === 'family' ? t('install.copiedBtn') : t('install.copyBtn')}</span>
        </button>
      </div>

      {/* App config tabs */}
      <TabsRoot
        value={activeApp()}
        onValueChange={(val) => setActiveApp(val as AppConfigTarget)}
        class="space-y-3"
      >
        <div class="max-w-full overflow-x-auto pb-0.5">
          <PillTabsList class="flex-wrap">
            <For each={snippets()}>
              {(snippet) => <PillTab value={snippet.id} class="px-2.5">{snippet.label}</PillTab>}
            </For>
          </PillTabsList>
        </div>

        <For each={snippets()}>
          {(snippet) => (
            <TabsPanel value={snippet.id} class="[[hidden]]:hidden">
              <div class="overflow-hidden rounded-md border border-border bg-surface-elevated">
                <div class="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
                  <span class="font-mono text-xs text-subtle">
                    {snippet.filename}
                  </span>
                  <button
                    type="button"
                    onClick={() => copy(snippet.id, snippet.code)}
                    class="inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-full border border-border-strong bg-surface px-2.5 font-mono text-xs text-ink transition-colors hover:border-ink/40"
                  >
                    <span
                      class={
                        copiedKey() === snippet.id
                          ? 'i-lucide-check text-xs text-accent-alt'
                          : 'i-lucide-copy text-xs'
                      }
                    />
                    <span>
                      {copiedKey() === snippet.id ? t('install.copiedBtn') : t('install.copyBtn')}
                    </span>
                  </button>
                </div>
                <pre class="m-0 overflow-x-auto p-4 font-mono text-xs leading-relaxed text-ink">
                  <code>{snippet.code}</code>
                </pre>
                <Show when={snippet.needsBakedFont}>
                  <div class="border-t border-border bg-accent/10 px-4 py-2 font-mono text-xs text-accent-ink">
                    {t('choose.appNeedsBakeNote')}
                  </div>
                </Show>
              </div>
            </TabsPanel>
          )}
        </For>
      </TabsRoot>

      {/* Verification test string */}
      <div class="overflow-hidden rounded-md border border-border bg-bg/60">
        <div class="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <span class="font-mono text-xs font-medium text-muted">
            {t('choose.verifyTitle')}
          </span>
          <button
            type="button"
            onClick={() => copy('verify', verifyText())}
            class="inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-full border border-border-strong bg-surface-elevated px-2.5 font-mono text-xs text-ink transition-colors hover:border-ink/40"
          >
            <span
              class={
                copiedKey() === 'verify'
                  ? 'i-lucide-check text-xs text-accent-alt'
                  : 'i-lucide-copy text-xs'
              }
            />
            <span>{copiedKey() === 'verify' ? t('install.copiedBtn') : t('install.copyBtn')}</span>
          </button>
        </div>
        <pre
          class="m-0 overflow-x-auto p-4 font-mono text-sm leading-relaxed text-ink"
          style={{
            '--ff': verifyFontFamily(),
            'font-feature-settings': props.config.selection.ligature ? '"calt" 1' : '"calt" 0',
          }}
        >
          <code style={{ '--ff': verifyFontFamily() }}>{verifyText()}</code>
        </pre>
      </div>
    </div>
  )
}
