import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import { buildPackageRecipes } from '../data/install-recipes'
import { buildChoosePath, useI18n } from '../i18n'
import { getRecommendedConfig, type UnifiedFontConfig } from '../lib/font-config'
import { REPO_RELEASES_URL, resolvePrebuiltArchive } from '../lib/release-matrix'
import { Combobox, type ComboboxOption, PillTab, PillTabsList, SectionHeader, TabsPanel, TabsRoot } from './ui'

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

  const editionOptions = createMemo<readonly (ComboboxOption & { value: QuickEdition })[]>(() => {
    const cjk = effectiveConfig().selection.cjk
    const cjkTag = (cjk === 'none' ? 'cn' : cjk).toUpperCase()
    return [
      { value: 'standard', label: 'Maple Mono' },
      { value: 'nf', label: 'Maple Mono NF' },
      { value: 'cjk', label: `Maple Mono NF ${cjkTag}` },
      { value: 'normal', label: 'Maple Mono Normal' },
    ]
  })
  const selectedEdition = createMemo(
    () => editionOptions().find((opt) => opt.value === edition()) ?? editionOptions()[0]!,
  )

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
      <div class="section-shell grid grid-cols-1 items-center gap-8 lg:grid-cols-[minmax(0,0.68fr)_minmax(0,1.32fr)] lg:gap-12">
        <div class="space-y-5">
          <SectionHeader
            eyebrow={t('install.eyebrow')}
            title={t('install.title')}
            copy={t('install.copy')}
          />

          <div class="inview-1 flex flex-wrap items-center gap-4">
            <a href={buildChoosePath(locale())} class="pill-primary">
              <span class="i-lucide-sparkles text-[14px]" />
              <span>{t('install.chooseGuideCta')}</span>
            </a>
            <a
              href={REPO_RELEASES_URL}
              target="_blank"
              rel="noreferrer"
              class="inline-flex items-center gap-1.5 font-mono text-[12.5px] text-[var(--muted)] underline decoration-[var(--border-strong)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
            >
              <svg aria-hidden="true" viewBox="0 0 24 24" class="size-3.5 shrink-0 fill-current">
                <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
              </svg>
              <span>{t('footer.releases')}</span>
              <span class="i-lucide-arrow-up-right text-[13px]" />
            </a>
          </div>
        </div>

        <TabsRoot defaultValue="homebrew" class="inview-2 specimen-card overflow-hidden">
          <div class="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-4 py-3">
            <div class="max-w-full overflow-x-auto pb-0.5">
              <PillTabsList>
                <For each={recipes()}>
                  {(tab) => <PillTab value={tab.id}>{tab.label}</PillTab>}
                </For>
              </PillTabsList>
            </div>
            <Combobox
              items={editionOptions()}
              value={selectedEdition()}
              onValueChange={(next) => setEdition(next.value)}
              ariaLabel="Edition"
              size="sm"
              class="w-48 shrink-0"
              popupClass="min-w-48"
            />
          </div>

          <For each={recipes()}>
            {(tab) => (
              <TabsPanel value={tab.id} class="p-4 sm:px-5 sm:py-4.5 [[hidden]]:hidden">
                <div class="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                  <div class="min-w-0 space-y-1 overflow-x-auto">
                    <pre class="m-0 font-mono text-[13px] leading-[1.6] text-[var(--ink)] sm:text-[13.5px]">
                      <code>{tab.command}</code>
                    </pre>
                    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] font-light text-[var(--subtle)]">
                      <span>{tab.platform}</span>
                      <span aria-hidden="true">·</span>
                      <a
                        href={archive().githubUrl}
                        target="_blank"
                        rel="noreferrer"
                        class="transition-colors hover:(text-[var(--ink)] underline underline-offset-4)"
                      >
                        {archive().archiveName}
                      </a>
                      <Show when={!tab.exactSupport}>
                        <span class="text-[var(--accent)]">· {t('choose.pkgFallbackBadge')}</span>
                      </Show>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => copyCommand(tab.id, tab.command)}
                    class="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 self-start rounded-full border border-[var(--border-strong)] bg-[var(--bg)]/60 px-3 font-mono text-[11.5px] text-[var(--ink)] transition-colors hover:(border-[var(--ink)]/40 bg-[var(--surface-elevated)]) sm:self-center"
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
              </TabsPanel>
            )}
          </For>
        </TabsRoot>
      </div>
    </section>
  )
}
