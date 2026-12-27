import { Tabs } from 'brace-ui/tabs'
import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import { INSTALL_TABS } from '../data/install'
import { useI18n } from '../i18n'
import { SectionHeader } from './ui'

export function InstallSection(): JSX.Element {
  const { t } = useI18n()
  const [copiedId, setCopiedId] = createSignal<string | null>(null)

  const copyCommand = async (id: string, command: string) => {
    try {
      await navigator.clipboard.writeText(command)
      setCopiedId(id)
      window.setTimeout(() => {
        setCopiedId((curr) => (curr === id ? null : curr))
      }, 1600)
    } catch {
      // Ignore clipboard failures in restricted contexts.
    }
  }

  return (
    <section id="install" class="editorial-rule py-24 sm:py-28">
      <div class="section-shell grid grid-cols-1 items-start gap-10 lg:grid-cols-[minmax(0,0.72fr)_minmax(0,1.28fr)] lg:gap-16">
        <SectionHeader
          eyebrow={t('install.eyebrow')}
          title={t('install.title')}
          copy={t('install.copy')}
        />

        <div class="inview-1">
          <Tabs.Root defaultValue="homebrew" class="w-full">
            <Tabs.List class="relative z-1 -mb-px flex flex-nowrap gap-1 overflow-x-auto sm:flex-wrap sm:overflow-visible">
              <For each={INSTALL_TABS}>
                {(tab) => (
                  <Tabs.Tab
                    value={tab.id}
                    class="flex h-10 shrink-0 cursor-pointer items-center justify-center whitespace-nowrap rounded-t-[10px] border border-transparent px-3.5 font-mono text-[12px] text-[var(--muted)] outline-none transition-colors hover:text-[var(--ink)] data-active:(border-[var(--border)] border-b-[var(--surface-elevated)] bg-[var(--surface-elevated)] font-semibold text-[var(--ink)]) sm:px-4"
                  >
                    {tab.label}
                  </Tabs.Tab>
                )}
              </For>
            </Tabs.List>

            <div class="rounded-b-[14px] rounded-tr-[14px] border border-[var(--border)] bg-[var(--surface-elevated)]">
              <For each={INSTALL_TABS}>
                {(tab) => (
                  <Tabs.Panel value={tab.id} class="p-4 sm:p-6 [[hidden]]:hidden">
                    <div class="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                      <div class="min-w-0 space-y-1.5 overflow-x-auto">
                        <pre class="m-0 font-mono text-[13px] leading-[1.65] text-[var(--ink)] sm:text-[14px]">
                          <code>{tab.command}</code>
                        </pre>
                        {tab.note && (
                          <p class="font-mono text-[11px] font-light text-[var(--subtle)]">
                            {tab.note}
                          </p>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => copyCommand(tab.id, tab.command)}
                        class="inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 self-start rounded-full border border-[var(--border-strong)] bg-[var(--surface)] px-3.5 font-mono text-[12px] text-[var(--ink)] transition-colors hover:(border-[var(--ink)]/40 bg-[var(--bg)]) sm:self-center"
                      >
                        <span
                          class={
                            copiedId() === tab.id
                              ? 'i-lucide-check text-[13px] text-[var(--sage)]'
                              : 'i-lucide-copy text-[13px]'
                          }
                        />
                        <span>
                          {copiedId() === tab.id ? t('install.copiedBtn') : t('install.copyBtn')}
                        </span>
                      </button>
                    </div>
                  </Tabs.Panel>
                )}
              </For>
            </div>
          </Tabs.Root>
        </div>
      </div>
    </section>
  )
}
