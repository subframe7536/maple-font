import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import { buildChoosePath, buildPlaygroundPath, useI18n } from '../../i18n'
import { resolveAcquisitionPlan } from '../../lib/acquisition'
import { buildHrefWithConfig, getRecommendedConfig, type UnifiedFontConfig } from '../../lib/font-config'
import {
  DEFAULT_RELEASE_TAG,
  formatFileSize,
  RELEASE_ASSETS,
  REPO_RELEASES_URL,
  resolveExactFamilyName,
} from '../../lib/release-matrix'
import { AppConfigCard } from '../AppConfigCard'
import { GitHubIcon, PillTab, PillTabsList, TabsPanel, TabsRoot } from '../ui'
import { ManualInstallGrid } from './ManualInstallGrid'

const SPONSOR_LINKS = [
  {
    id: 'coffee',
    href: 'https://www.buymeacoffee.com/subframe753',
    icon: 'i-lucide-coffee',
    label: 'Buy Me a Coffee',
    btnClass: 'bg-[#5f7fff] text-white',
    iconClass: 'text-[#ffdd00]',
    arrowClass: 'text-white/75',
  },
  {
    id: 'wise',
    href: 'https://wise.com/pay/me/hwcn8yv',
    icon: 'i-lucide-send',
    label: 'Wise',
    btnClass: 'bg-[#9fe870] text-black',
    iconClass: 'text-black/85',
    arrowClass: 'text-black/60',
  },
  {
    id: 'afdian',
    href: 'https://afdian.com/a/subframe7536',
    icon: 'i-lucide-zap',
    label: null,
    btnClass: 'bg-[#946ce6] text-white',
    iconClass: 'text-white/90',
    arrowClass: 'text-white/75',
  },
] as const

export function SponsorCard(): JSX.Element {
  const { t } = useI18n()
  return (
    <div class="specimen-card space-y-4 border-border bg-surface/75 p-5 sm:p-6">
      <div class="space-y-1">
        <p class="m-0 flex items-center gap-2 font-mono text-sm font-semibold text-ink">
          <span aria-hidden="true" class="i-lucide-heart shrink-0 text-sm text-muted" />
          <span>{t('choose.sponsorTitle')}</span>
        </p>
        <p class="m-0 font-mono text-xs font-light leading-relaxed text-muted">
          {t('choose.sponsorDesc')}
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2.5">
        <For each={SPONSOR_LINKS}>
          {(item) => (
            <a
              href={item.href}
              target="_blank"
              rel="noreferrer"
              class={[
                'inline-flex h-9 items-center justify-center gap-2 rounded-lg px-4 font-mono text-xs font-semibold transition-opacity hover:opacity-90 focus-visible:(outline-2 outline-accent outline-offset-2)',
                item.btnClass,
              ]}
            >
              <span aria-hidden="true" class={[item.icon, 'text-sm', item.iconClass]} />
              <span>{item.label ?? t('choose.sponsorAfdian')}</span>
              <span aria-hidden="true" class={['i-lucide-arrow-up-right text-xs', item.arrowClass]} />
            </a>
          )}
        </For>
      </div>
    </div>
  )
}

interface ChecklistItem {
  label: string
  included: boolean
}

function FeatureChecklist(props: { items: readonly ChecklistItem[] }): JSX.Element {
  return (
    <ul class="m-0 list-none space-y-2 p-0 font-mono text-xs">
      <For each={props.items}>
        {(item) => (
          <li class="flex items-start gap-2 leading-relaxed">
            <span
              aria-hidden="true"
              class={[
                'mt-0.5 shrink-0 text-sm',
                item.included ? 'i-lucide-check text-accent-alt' : 'i-lucide-minus text-subtle/70',
              ]}
            />
            <span class={item.included ? 'text-ink' : 'text-subtle'}>{item.label}</span>
          </li>
        )}
      </For>
    </ul>
  )
}

export function DownloadView(): JSX.Element {
  const { locale, t } = useI18n()
  const [quickGuideOpen, setQuickGuideOpen] = createSignal(false)
  const [lastQuickCardId, setLastQuickCardId] = createSignal<'latin' | 'full' | null>(null)
  const [quickGuideTab, setQuickGuideTab] = createSignal<'apps' | 'manual'>('apps')
  let guideDrawerEl: HTMLDivElement | undefined

  const baseConfig = createMemo(() => getRecommendedConfig(locale()))
  const playgroundHref = createMemo(() => buildHrefWithConfig(buildPlaygroundPath(locale()), baseConfig()))
  const chooseHref = createMemo(() => `${buildChoosePath(locale())}?step=format`)

  const editionCards = createMemo(() => {
    const base = baseConfig()
    const fullConfig: UnifiedFontConfig = {
      ...base,
      selection: { ...base.selection, nerdFont: 'default' },
      build: { ...base.build, format: 'ttf', hinted: false },
    }
    const latinConfig: UnifiedFontConfig = {
      ...base,
      selection: { ...base.selection, cjk: 'none', nerdFont: 'none' },
      build: { ...base.build, format: 'ttf', hinted: false },
    }
    const fullPlan = resolveAcquisitionPlan(fullConfig)
    const latinPlan = resolveAcquisitionPlan(latinConfig)
    let fullReason = t('choose.recReasonNf')
    if (base.selection.cjk === 'cn') fullReason = t('choose.recReasonCn')
    else if (base.selection.cjk === 'tc') fullReason = t('choose.recReasonTc')
    else if (base.selection.cjk === 'jp') fullReason = t('choose.recReasonJp')
    else if (base.selection.cjk === 'kr') fullReason = t('choose.recReasonKr')
    const hasCjk = base.selection.cjk !== 'none'

    return [
      {
        id: 'latin' as const,
        primary: false,
        badge: t('choose.latinBadge'),
        family: resolveExactFamilyName({
          baseFamily: 'Maple Mono',
          style: 'default',
          ligature: true,
          width: 'default',
          nerdFont: 'none',
          cjk: 'none',
        }),
        reason: t('choose.recReasonLatin'),
        config: latinConfig,
        plan: latinPlan,
        sizeLabel: latinPlan.prebuilt.sizeBytes ? formatFileSize(latinPlan.prebuilt.sizeBytes) : null,
        features: [
          { label: t('choose.featLatin'), included: true },
          { label: t('choose.featLigatureItalic'), included: true },
          { label: t('choose.featStaticTtf'), included: true },
          { label: t('choose.featNoNerdFont'), included: false },
          ...(hasCjk ? [{ label: t('choose.featNoCjk'), included: false }] : []),
        ] satisfies ChecklistItem[],
      },
      {
        id: 'full' as const,
        primary: true,
        badge: t('choose.recommendedBadge'),
        family: resolveExactFamilyName({
          baseFamily: 'Maple Mono',
          style: 'default',
          ligature: true,
          width: 'default',
          nerdFont: 'default',
          cjk: base.selection.cjk,
        }),
        reason: fullReason,
        config: fullConfig,
        plan: fullPlan,
        sizeLabel: fullPlan.prebuilt.sizeBytes ? formatFileSize(fullPlan.prebuilt.sizeBytes) : null,
        features: [
          { label: t('choose.featLatin'), included: true },
          { label: t('choose.featLigatureItalic'), included: true },
          { label: t('choose.featStaticTtf'), included: true },
          { label: t('choose.featNerdFont'), included: true },
          ...(hasCjk ? [{ label: t('choose.featCjk'), included: true }] : []),
        ] satisfies ChecklistItem[],
      },
    ]
  })

  const customFeatures = createMemo<ChecklistItem[]>(() => [
    { label: t('choose.featFormats'), included: true },
    { label: t('choose.featStyles'), included: true },
    { label: t('choose.featWidths'), included: true },
    { label: t('choose.featLangIcons'), included: true },
    { label: t('choose.featLivePreview'), included: true },
  ])

  const quickDownloadedCard = createMemo(() => {
    const id = lastQuickCardId()
    if (!id) return null
    return editionCards().find((c) => c.id === id) ?? null
  })

  const openQuickGuide = (cardId: 'latin' | 'full') => {
    setLastQuickCardId(cardId)
    setQuickGuideTab('apps')
    const wasOpen = quickGuideOpen()
    setQuickGuideOpen(true)
    if (!wasOpen && typeof window !== 'undefined') {
      window.setTimeout(() => {
        guideDrawerEl?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
      }, 160)
    }
  }

  return (
    /* Width and horizontal padding match SiteHeader exactly */
    <div class="mx-auto w-full max-w-[1160px] space-y-6 px-3 py-8 sm:px-6 lg:px-8 xl:px-12 pb-14">
      <div class="space-y-3">
        <h1 class="section-title mt-0 pl-[21px] text-[clamp(2rem,3.6vw,2.7rem)] sm:pl-[25px]">
          {t('choose.welcomeTitle')}
        </h1>
        <Show when={RELEASE_ASSETS.channel === 'beta'}>
          <div class="flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-md border border-accent/40 bg-accent-soft/70 px-5 py-2.5 font-mono text-xs text-ink sm:px-6">
            <span aria-hidden="true" class="i-lucide-triangle-alert shrink-0 text-sm text-accent-ink" />
            <span>{t('choose.betaNotice').replace('{tag}', DEFAULT_RELEASE_TAG)}</span>
            <a
              href={`${REPO_RELEASES_URL}/latest`}
              target="_blank"
              rel="noreferrer"
              class="inline-flex items-center gap-1 font-semibold text-accent-ink underline decoration-accent/50 underline-offset-4 transition-colors hover:decoration-accent"
            >
              <span>{t('choose.latestStableLink')}</span>
              <span aria-hidden="true" class="i-lucide-arrow-up-right text-xs" />
            </a>
          </div>
        </Show>
      </div>

      <SponsorCard />

      {/* Pricing-style 3-column edition comparison + smooth collapsible install guide */}
      <div>
        <div class="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:items-stretch">
          <For each={editionCards()}>
            {(card) => (
              <div
                class={[
                  'specimen-card flex flex-col justify-between gap-6 p-6',
                  card.primary
                    ? 'border-accent/60 bg-surface-elevated ring-1 ring-accent/25'
                    : 'border-border bg-surface/90',
                ]}
              >
                <div class="space-y-4">
                  <div class="space-y-2">
                    <div class="flex flex-wrap items-center gap-2">
                      <span
                        class={[
                          'rounded-full px-2.5 py-0.5 font-mono text-xs font-semibold uppercase tracking-wider',
                          card.primary
                            ? 'bg-accent-soft text-accent-ink'
                            : 'bg-accent-alt-soft text-accent-alt',
                        ]}
                      >
                        {card.badge}
                      </span>
                      <Show when={card.plan.prebuilt.channel === 'beta'}>
                        <span class="rounded-full border border-accent/35 bg-bg px-2 py-0.5 font-mono text-xs font-medium text-accent-ink">
                          {t('choose.beta')}
                        </span>
                      </Show>
                    </div>
                    <h2 class="m-0 font-mono text-xl font-bold tracking-tight text-ink">
                      {card.family}
                    </h2>
                    <p class="m-0 font-mono text-xs font-light leading-relaxed text-muted">
                      {card.reason}
                    </p>
                  </div>

                  <div class="border-y border-border py-3 font-mono">
                    <div class="text-lg font-bold tabular-nums text-ink">
                      {card.sizeLabel ?? card.plan.prebuilt.releaseTag}
                    </div>
                    <div class="mt-0.5 truncate text-xs tabular-nums text-subtle">
                      {card.plan.prebuilt.archiveName} · {card.plan.prebuilt.releaseTag}
                    </div>
                  </div>

                  <FeatureChecklist items={card.features} />
                </div>

                <a
                  href={card.plan.prebuilt.githubUrl}
                  target="_blank"
                  rel="noreferrer"
                  onClick={() => openQuickGuide(card.id)}
                  class={[
                    card.primary ? 'pill-primary' : 'pill-accent-alt',
                    'h-10 w-full justify-center px-4 text-xs',
                  ]}
                >
                  <span class="i-lucide-download text-sm" />
                  <span>{t('choose.downloadNow')}</span>
                </a>
              </div>
            )}
          </For>

          {/* Column 3: Custom wizard entry (/choose) */}
          <div class="specimen-card flex flex-col justify-between gap-6 border-border bg-surface/90 p-6">
            <div class="space-y-4">
              <div class="space-y-2">
                <span class="inline-block rounded-full border border-border-strong bg-bg px-2.5 py-0.5 font-mono text-xs font-semibold uppercase tracking-wider text-muted">
                  {t('choose.colCustomBadge')}
                </span>
                <h2 class="m-0 font-mono text-xl font-bold tracking-tight text-ink">
                  {t('choose.colCustomTitle')}
                </h2>
                <p class="m-0 font-mono text-xs font-light leading-relaxed text-muted">
                  {t('choose.colCustomDesc')}
                </p>
              </div>

              <div class="border-y border-border py-3 font-mono">
                <div class="text-lg font-bold tabular-nums text-ink">
                  {t('choose.colCustomSteps')}
                </div>
                <div class="mt-0.5 truncate text-xs text-subtle">
                  {t('choose.stepFormat')} · {t('choose.stepStyle')} · {t('choose.stepWidth')} · {t('choose.stepLanguage')} · {t('choose.stepIcons')}
                </div>
              </div>

              <FeatureChecklist items={customFeatures()} />
            </div>

            <a
              href={chooseHref()}
              class="pill-secondary h-10 w-full justify-center px-4 text-xs"
            >
              <span>{t('choose.colCustomCta')}</span>
              <span class="i-lucide-arrow-right text-sm" />
            </a>
          </div>
        </div>

        {/* Smooth CSS-grid expandable install & config guide */}
        <div
          ref={guideDrawerEl}
          data-open={quickGuideOpen() ? 'true' : 'false'}
          aria-hidden={quickGuideOpen() ? undefined : 'true'}
          class="choose-guide-drawer"
        >
          <div class="choose-guide-drawer-inner">
            <Show when={quickDownloadedCard()}>
              {(card) => (
                <div class="specimen-card space-y-5 border-accent/40 bg-surface-elevated p-5 sm:p-6">
                  <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
                    <div class="space-y-0.5">
                      <p class="m-0 font-mono text-sm font-bold text-ink">
                        {t('choose.quickGuideTitle')}
                      </p>
                      <p class="m-0 font-mono text-xs text-muted">
                        {card().family} · {card().plan.prebuilt.archiveName}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setQuickGuideOpen(false)}
                      class="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full border border-border-strong bg-surface px-3 font-mono text-xs text-muted transition-colors hover:text-ink"
                    >
                      <span class="i-lucide-x text-xs" />
                      <span>{t('choose.quickGuideClose')}</span>
                    </button>
                  </div>

                  <TabsRoot
                    value={quickGuideTab()}
                    onValueChange={(v) => setQuickGuideTab(v as 'apps' | 'manual')}
                    class="space-y-4"
                  >
                    <PillTabsList>
                      <PillTab value="apps">{t('choose.tabApps')}</PillTab>
                      <PillTab value="manual">{t('choose.tabManual')}</PillTab>
                    </PillTabsList>

                    <TabsPanel value="apps" class="choose-guide-panel [[hidden]]:hidden">
                      <AppConfigCard config={card().config} />
                    </TabsPanel>

                    <TabsPanel value="manual" class="choose-guide-panel [[hidden]]:hidden">
                      <ManualInstallGrid />
                    </TabsPanel>
                  </TabsRoot>
                </div>
              )}
            </Show>
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 pt-2 font-mono text-xs text-muted">
        <a
          href={playgroundHref()}
          class="inline-flex items-center gap-1.5 underline decoration-border-strong underline-offset-4 transition-colors hover:(text-ink decoration-accent)"
        >
          <span class="i-lucide-sliders-horizontal text-sm" />
          <span>{t('choose.advancedPlayground')}</span>
        </a>
        <a
          href={REPO_RELEASES_URL}
          target="_blank"
          rel="noreferrer"
          class="inline-flex items-center gap-1.5 underline decoration-border-strong underline-offset-4 transition-colors hover:(text-ink decoration-accent)"
        >
          <GitHubIcon class="text-sm" />
          <span>{t('choose.allReleases')}</span>
          <span class="i-lucide-arrow-up-right text-sm" />
        </a>
      </div>
    </div>
  )
}
