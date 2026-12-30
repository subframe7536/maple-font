import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import { buildPackageRecipes } from '../data/install-recipes'
import { buildDownloadPath, useI18n } from '../i18n'
import { createCopyFeedback } from '../lib/clipboard'
import { getRecommendedConfig, type UnifiedFontConfig } from '../lib/font-config'
import { REPO_RELEASES_URL, resolvePrebuiltArchive } from '../lib/release-matrix'
import { GitHubIcon, PillTab, PillTabsList, SampleCardHeader, SectionHeader, Select, type SelectOption, TabsPanel, TabsRoot, Tooltip, TooltipContent, TooltipTrigger } from './ui'

type QuickEdition = 'standard' | 'nf' | 'cjk' | 'normal'

export function InstallSection(): JSX.Element {
  const { locale, t } = useI18n()
  const { copiedKey: copiedId, copy: copyCommand } = createCopyFeedback(1600)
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

  const editionOptions = createMemo<readonly SelectOption<QuickEdition>[]>(() => {
    const cjk = effectiveConfig().selection.cjk
    const cjkTag = (cjk === 'none' ? 'cn' : cjk).toUpperCase()
    return [
      { value: 'standard', label: 'Maple Mono' },
      { value: 'nf', label: 'Maple Mono NF' },
      { value: 'cjk', label: `Maple Mono NF ${cjkTag}` },
      { value: 'normal', label: 'Maple Mono Normal' },
    ]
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

  return (
    <section id="install" class="editorial-section">
      <div class="section-shell grid grid-cols-1 items-center gap-8 lg:grid-cols-[minmax(0,0.82fr)_minmax(0,1.18fr)] lg:gap-12">
        <div class="text-rail space-y-5">
          <SectionHeader
            eyebrow={t('install.eyebrow')}
            title={t('install.title')}
            dotTone="accent-alt"
            inset={false}
          />

          <div class="inview-1 flex flex-wrap items-center gap-4">
            <a href={buildDownloadPath(locale())} class="pill-primary">
              <span class="i-lucide-sparkles text-sm" />
              <span>{t('install.chooseGuideCta')}</span>
            </a>
            <a
              href={`${REPO_RELEASES_URL}/latest`}
              target="_blank"
              rel="noreferrer"
              class="inline-flex items-center gap-1.5 font-mono text-xs text-muted underline decoration-border-strong underline-offset-4 transition-colors hover:(text-ink decoration-accent)"
            >
              <GitHubIcon class="text-sm" />
              <span>{t('install.latestRelease')}</span>
              <span class="i-lucide-arrow-up-right text-sm" />
            </a>
          </div>
        </div>

        <TabsRoot defaultValue="homebrew" class="inview-2 specimen-card overflow-hidden">
          <SampleCardHeader>
            {/* Optical alignment: align first tab text with the card text rail */}
            <div class="no-scrollbar -ml-[6px] min-w-0 max-w-full overflow-x-auto sm:-ml-[15px]">
              <PillTabsList>
                <For each={recipes()}>
                  {(tab) => <PillTab value={tab.id}>{tab.label}</PillTab>}
                </For>
              </PillTabsList>
            </div>
            <Select
              options={editionOptions()}
              value={edition()}
              onChange={setEdition}
              ariaLabel={t('install.editionAria')}
              size="sm"
              align="end"
              class="w-full shrink-0 sm:w-48"
            />
          </SampleCardHeader>

          <For each={recipes()}>
            {(tab) => (
              <TabsPanel value={tab.id} class="card-px card-py [[hidden]]:hidden">
                <div class="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                  <div class="min-w-0 space-y-1 overflow-x-auto">
                    <pre class="m-0 font-mono text-sm leading-relaxed text-ink">
                      <code>{tab.command}</code>
                    </pre>
                    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-xs font-light text-subtle">
                      <span>{tab.platform}</span>
                      <span aria-hidden="true">·</span>
                      <a
                        href={archive().githubUrl}
                        target="_blank"
                        rel="noreferrer"
                        class="transition-colors hover:(text-ink underline underline-offset-4)"
                      >
                        {archive().archiveName}
                      </a>
                      <Show when={archive().channel === 'beta'}>
                        <span class="rounded-full bg-accent-soft px-1.5 py-0.5 font-mono text-[11px] font-semibold text-accent-ink">
                          {archive().releaseTag} · {t('choose.beta')}
                        </span>
                      </Show>
                      <Show when={!tab.exactSupport}>
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            class="cursor-help text-accent-ink underline decoration-dotted underline-offset-4"
                          >
                            · {t('choose.pkgFallbackBadge')}
                          </TooltipTrigger>
                          <TooltipContent>{t('install.pkgFallbackHint')}</TooltipContent>
                        </Tooltip>
                      </Show>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => copyCommand(tab.id, tab.command)}
                    class="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 self-start rounded-full border border-border-strong bg-bg/60 px-3 font-mono text-xs text-ink transition-colors hover:(border-ink/40 bg-surface-elevated) sm:self-center"
                  >
                    <span
                      class={
                        copiedId() === tab.id
                          ? 'i-lucide-check text-sm text-accent-alt'
                          : 'i-lucide-copy text-sm'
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
