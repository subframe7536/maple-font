import { Tabs } from 'brace-ui/tabs'
import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import { buildPackageRecipes } from '../data/install-recipes'
import { buildChoosePath, useI18n } from '../i18n'
import { getRecommendedConfig, type UnifiedFontConfig } from '../lib/font-config'
import { REPO_RELEASES_URL, resolvePrebuiltArchive } from '../lib/release-matrix'
import { SectionHeader } from './ui'

type QuickEdition = 'standard' | 'nf' | 'cjk' | 'normal'

export function InstallSection(): JSX.Element {
  const { locale, t } = useI18n()
  const [copiedId, setCopiedId] = createSignal<string | null>(null)
  const [edition, setEdition] = createSignal<QuickEdition>(() =>
    locale() === 'en' ? 'standard' : 'cjk',
  )

  const effectiveConfig = createMemo<UnifiedFontConfig>(() => {
    const base = getRecommendedConfig(locale())
    const ed = edition()
    if (ed === 'standard') {
      return {
        ...base,
        selection: { ...base.selection, style: 'default', cjk: 'none', nerdFont: 'none' },
      }
    }
    if (ed === 'nf') {
      return {
        ...base,
        selection: { ...base.selection, style: 'default', cjk: 'none', nerdFont: 'default' },
      }
    }
    if (ed === 'normal') {
      return {
        ...base,
        selection: { ...base.selection, style: 'normal', cjk: 'none', nerdFont: 'none' },
      }
    }
    const cjkLocale = base.selection.cjk === 'none' ? 'cn' : base.selection.cjk
    return {
      ...base,
      selection: { ...base.selection, style: 'default', cjk: cjkLocale, nerdFont: 'default' },
    }
  })

  const recipes = createMemo(() => buildPackageRecipes(effectiveConfig()))
  const archive = createMemo(() =>
    resolvePrebuiltArchive({
      style: effectiveConfig().selection.style,
      ligature: effectiveConfig().selection.ligature,
      width: effectiveConfig().selection.width,
      cjk: effectiveConfig().selection.cjk,
      nerdFont: effectiveConfig().selection.nerdFont,
      format: 'ttf',
      hinted: true,
    }),
  )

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
    <section id="install" class="editorial-section">
      <div class="section-shell grid grid-cols-1 items-start gap-10 lg:grid-cols-[minmax(0,0.72fr)_minmax(0,1.28fr)] lg:gap-16">
        <div class="space-y-6">
          <SectionHeader
            eyebrow={t('install.eyebrow')}
            title={t('install.title')}
            copy={t('install.copy')}
          />

          <div class="inview-1 flex flex-wrap items-center gap-3">
            <a href={buildChoosePath(locale())} class="pill-primary">
              <span class="i-lucide-sparkles text-[14px]" />
              <span>{t('install.chooseGuideCta')}</span>
            </a>
            <a
              href={REPO_RELEASES_URL}
              target="_blank"
              rel="noreferrer"
              class="pill-secondary"
            >
              <span>{t('footer.releases')}</span>
              <span class="i-lucide-arrow-up-right text-[14px]" />
            </a>
          </div>
        </div>

        <div class="inview-2 space-y-4">
          {/* Quick edition switcher wired to dynamic package recipes */}
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex flex-wrap items-center gap-1.5">
              <For
                each={
                  [
                    { id: 'standard', label: 'Maple Mono' },
                    { id: 'nf', label: 'NF' },
                    {
                      id: 'cjk',
                      label: `NF-${(effectiveConfig().selection.cjk === 'none' ? 'cn' : effectiveConfig().selection.cjk).toUpperCase()}`,
                    },
                    { id: 'normal', label: 'Normal' },
                  ] as const
                }
              >
                {(opt) => (
                  <button
                    type="button"
                    aria-pressed={edition() === opt.id ? 'true' : 'false'}
                    onClick={() => setEdition(opt.id)}
                    class={[
                      'cursor-pointer rounded-full border px-3 py-1 font-mono text-[11.5px] transition-colors',
                      edition() === opt.id
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--surface)] text-[var(--muted)] hover:text-[var(--ink)]',
                    ]}
                  >
                    {opt.label}
                  </button>
                )}
              </For>
            </div>
            <a
              href={archive().githubUrl}
              target="_blank"
              rel="noreferrer"
              class="font-mono text-[11.5px] text-[var(--subtle)] underline decoration-[var(--border-strong)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
            >
              {archive().archiveName}
            </a>
          </div>

          <Tabs.Root defaultValue="homebrew" class="w-full">
            <Tabs.List class="relative z-1 -mb-px flex flex-nowrap gap-1 overflow-x-auto sm:flex-wrap sm:overflow-visible">
              <For each={recipes()}>
                {(tab) => (
                  <Tabs.Tab
                    value={tab.id}
                    class="flex h-10 shrink-0 cursor-pointer items-center justify-center whitespace-nowrap rounded-t-md border border-transparent px-3.5 font-mono text-[12px] text-[var(--muted)] outline-none transition-colors hover:text-[var(--ink)] data-active:(border-[var(--border)] border-b-[var(--surface-elevated)] bg-[var(--surface-elevated)] font-semibold text-[var(--ink)]) sm:px-4"
                  >
                    {tab.label}
                  </Tabs.Tab>
                )}
              </For>
            </Tabs.List>

            <div class="rounded-b-lg rounded-tr-lg border border-[var(--border)] bg-[var(--surface-elevated)]">
              <For each={recipes()}>
                {(tab) => (
                  <Tabs.Panel value={tab.id} class="p-4 sm:p-6 [[hidden]]:hidden">
                    <div class="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                      <div class="min-w-0 space-y-1.5 overflow-x-auto">
                        <pre class="m-0 font-mono text-[13px] leading-[1.65] text-[var(--ink)] sm:text-[14px]">
                          <code>{tab.command}</code>
                        </pre>
                        <div class="flex flex-wrap items-center gap-2 font-mono text-[11px] font-light text-[var(--subtle)]">
                          <span>{tab.platform}</span>
                          <Show when={!tab.exactSupport}>
                            <span class="text-[var(--accent)]">· {t('choose.pkgFallbackBadge')}</span>
                          </Show>
                        </div>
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
