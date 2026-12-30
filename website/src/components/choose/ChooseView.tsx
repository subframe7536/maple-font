import { useLocation, useNavigate } from '@solidjs/router'
import { Stepper } from 'brace-ui/stepper'
import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import {
  CJK_REGION_BY_KEY,
  cjkFontFamily,
  NORMAL_PRESET_FEATURES,
  toFontFeatureSettings,
  widthFontFamily,
} from '../../data/features'
import { buildPackageRecipes } from '../../data/install-recipes'
import { buildPlaygroundPath, useI18n } from '../../i18n'
import { resolveAcquisitionPlan } from '../../lib/acquisition'
import { createCopyFeedback } from '../../lib/clipboard'
import {
  buildEffectiveFeatureSet,
  buildHrefWithConfig,
  getRecommendedConfig,
  fontConfigQuery,
  parseFontConfigFromParams,
  saveSessionConfig,
  serializeFontConfigToParams,
  type UnifiedFontConfig,
} from '../../lib/font-config'
import {
  type ExportFontFormat,
  formatFileSize,
  isFormatAllowed,
  isHintedAllowed,
  isNerdFontAllowed,
  normalizeArchiveSelection,
  REPO_RELEASES_URL,
  resolveExactFamilyName,
} from '../../lib/release-matrix'
import { AppConfigCard } from '../AppConfigCard'
import { DialogContent, DialogRoot, GitHubIcon, PillTab, PillTabsList, Switch, TabsPanel, TabsRoot, Tooltip, TooltipContent, TooltipTrigger } from '../ui'
import { ChooseLivePreview } from './ChooseLivePreview'
import {
  type ChooseStepId,
  type GetTab,
  LANGUAGE_ITEMS,
  type PreviewMode,
  STEPS,
  WIDTH_ITEMS,
  WIDTH_SAMPLE_LINE,
} from './constants'

interface StepNavigatorProps {
  step: ChooseStepId
  prevLabel: string
  skipLabel: string
  nextLabel: string
  onSkipToGet: () => void
}

function StepNavigator(props: StepNavigatorProps): JSX.Element {
  return (
    <>
      <Stepper.Previous class="pill-secondary h-9 cursor-pointer px-4 text-xs disabled:(cursor-not-allowed opacity-40)">
        <span class="i-lucide-arrow-left text-sm" />
        <span>{props.prevLabel}</span>
      </Stepper.Previous>

      <div class="flex items-center gap-2.5">
        <Show when={props.step !== 'get' && props.step !== 'welcome'}>
          <button
            type="button"
            onClick={props.onSkipToGet}
            class="cursor-pointer font-mono text-xs text-muted transition-colors hover:text-ink"
          >
            {props.skipLabel}
          </button>
        </Show>

        <Show when={props.step !== 'get'}>
          <Stepper.Next class="pill-primary h-9 cursor-pointer px-4 text-xs">
            <span>{props.nextLabel}</span>
            <span class="i-lucide-arrow-right text-sm" />
          </Stepper.Next>
        </Show>
      </div>
    </>
  )
}

const SPONSOR_LINKS = [
  {
    id: 'coffee',
    href: 'https://www.buymeacoffee.com/subframe753',
    icon: 'i-lucide-coffee',
    label: 'Buy Me a Coffee',
  },
  {
    id: 'wise',
    href: 'https://wise.com/pay/me/hwcn8yv',
    icon: 'i-lucide-send',
    label: 'Wise',
  },
  {
    id: 'afdian',
    href: 'https://afdian.com/a/subframe7536',
    icon: 'i-lucide-zap',
    label: null,
  },
] as const

function SponsorCard(): JSX.Element {
  const { t } = useI18n()
  return (
    <div class="specimen-card space-y-3 border-border bg-surface/75 p-4.5 sm:p-5">
      <div class="space-y-1">
        <p class="m-0 flex items-center gap-2 font-mono text-sm font-semibold text-ink">
          <span aria-hidden="true" class="i-lucide-heart shrink-0 text-sm text-accent-ink" />
          <span>{t('choose.sponsorTitle')}</span>
        </p>
        <p class="m-0 font-mono text-xs font-light leading-relaxed text-muted">
          {t('choose.sponsorDesc')}
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <For each={SPONSOR_LINKS}>
          {(item) => (
            <a
              href={item.href}
              target="_blank"
              rel="noreferrer"
              class="pill-secondary h-8 px-3.5 text-xs"
            >
              <span aria-hidden="true" class={[item.icon, 'text-sm text-accent-ink']} />
              <span>{item.label ?? t('choose.sponsorAfdian')}</span>
              <span aria-hidden="true" class="i-lucide-arrow-up-right text-xs text-subtle" />
            </a>
          )}
        </For>
      </div>
    </div>
  )
}

export function ChooseView(): JSX.Element {
  const { locale, t } = useI18n()
  const location = useLocation()
  const [hydrated, setHydrated] = createSignal(false)
  onSettled(() => {
    setHydrated(true)
  })
  const navigate = useNavigate()
  const query = createMemo(() => fontConfigQuery(hydrated() ? location.search : ''))
  const urlStep = createMemo<ChooseStepId>(() => {
    if (!query()) return 'welcome'
    const step = new URLSearchParams(location.search).get('step') as ChooseStepId
    return STEPS.includes(step) ? step : 'get'
  })
  const [step, setStep] = createSignal<ChooseStepId>(() => urlStep())
  const [direction, setDirection] = createSignal<'none' | 'forward' | 'backward'>('none')
  const [config, setConfig] = createSignal<UnifiedFontConfig>(() =>
    query() ? parseFontConfigFromParams(new URLSearchParams(query()), getRecommendedConfig('en')) : getRecommendedConfig(locale()),
  )
  const [previewMode, setPreviewMode] = createSignal<PreviewMode>('agent')
  const [previewLockedByUser, setPreviewLockedByUser] = createSignal(false)
  const [previewFontSize, setPreviewFontSize] = createSignal(12)
  const [previewWeight, setPreviewWeight] = createSignal(400)
  const [compareDefault, setCompareDefault] = createSignal(false)
  const [mobilePreviewOpen, setMobilePreviewOpen] = createSignal(false)
  const [getTab, setGetTab] = createSignal<GetTab>('download')
  const { copiedKey, copy: copyText } = createCopyFeedback(1600)
  const [widthMeasurePx, setWidthMeasurePx] = createSignal(420)
  const [widthBoxEl, setWidthBoxEl] = createSignal<HTMLDivElement | undefined>()
  let stepBody: HTMLDivElement | undefined
  let mobileScrollEl: HTMLDivElement | undefined

  onSettled(() => {
    const body = stepBody
    const frame = body?.parentElement
    if (!body || !frame || typeof ResizeObserver === 'undefined') return
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
    let height = body.offsetHeight
    let animation: Animation | undefined
    const observer = new ResizeObserver(() => {
      const next = body.offsetHeight
      if (!next || next === height) return
      const from = animation?.playState === 'running' ? frame.getBoundingClientRect().height : height
      animation?.cancel()
      height = next
      if (!reduced.matches && from) {
        animation = frame.animate(
          [{ height: `${from}px`, overflow: 'clip' }, { height: `${next}px`, overflow: 'clip' }],
          { duration: 280, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
        )
      }
    })
    observer.observe(body)
    return () => {
      observer.disconnect()
      animation?.cancel()
    }
  })



  // Save config locally on change for continuity across pages.
  createEffect(
    () => (hydrated() ? config() : null),
    (cfg) => {
      if (cfg) saveSessionConfig(cfg)
    },
  )

  // Measure available width container for dynamic column count calculation.
  createEffect(
    () => widthBoxEl(),
    (el) => {
      if (typeof window === 'undefined' || !el) return
      const update = () => {
        setWidthMeasurePx(Math.max(180, el.clientWidth - 32))
      }
      update()
      const ro = new ResizeObserver(update)
      ro.observe(el)
      return () => ro.disconnect()
    },
  )

  // An edit belongs to the current history entry. Replacing it lets Back and
  // reload restore the user's selection without creating history per control.
  const rememberChoice = (next: UnifiedFontConfig | null, at: ChooseStepId) => {
    const params = new URLSearchParams(location.search)
    for (const key of new URLSearchParams(fontConfigQuery(location.search)).keys()) params.delete(key)
    params.delete('step')
    if (next) {
      for (const [key, value] of serializeFontConfigToParams(next)) params.set(key, value)
      params.set('step', at)
    }
    const search = params.toString()
    navigate(`${location.pathname}${search ? `?${search}` : ''}${location.hash}`, { replace: true, scroll: false })
  }
  const editConfig = (edit: (current: UnifiedFontConfig) => UnifiedFontConfig) => {
    const next = edit(config())
    setConfig(next)
    rememberChoice(next, step())
  }

  // Sync default preview mode to active question unless user manually selected one.
  const goToStep = (next: ChooseStepId, remember = true) => {
    const prevIdx = STEPS.indexOf(step())
    const nextIdx = STEPS.indexOf(next)
    if (prevIdx !== nextIdx) {
      setDirection(nextIdx > prevIdx ? 'forward' : 'backward')
    }
    setStep(next)
    if (prevIdx !== nextIdx) {
      mobileScrollEl?.scrollTo({ top: 0 })
    }
    if (remember && prevIdx !== nextIdx) rememberChoice(config(), next)
    if (!previewLockedByUser()) {
      if (next === 'language') setPreviewMode('markdown')
      else if (next === 'icons') setPreviewMode('terminal')
      else if (next === 'welcome') setPreviewMode('agent')
      else setPreviewMode('code')
    }
  }

  const stepIndex = createMemo(() => STEPS.indexOf(step()))
  const plan = createMemo(() => resolveAcquisitionPlan(config()))
  const downloadable = createMemo(() => plan().mode === 'prebuilt' || plan().mode === 'app-config')
  const recipes = createMemo(() => downloadable() ? buildPackageRecipes(config()).filter((recipe) => recipe.exactSupport) : [])
  const welcomeCards = createMemo(() => {
    const base = getRecommendedConfig(locale())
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
    return [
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
        plan: fullPlan,
        sizeLabel: fullPlan.prebuilt.sizeBytes ? formatFileSize(fullPlan.prebuilt.sizeBytes) : null,
      },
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
        plan: latinPlan,
        sizeLabel: latinPlan.prebuilt.sizeBytes ? formatFileSize(latinPlan.prebuilt.sizeBytes) : null,
      },
    ]
  })
  const effectiveFeatures = createMemo(() => buildEffectiveFeatureSet(config()))
  const featureSettings = createMemo(() => toFontFeatureSettings(effectiveFeatures()))
  const exactFamily = createMemo(() =>
    resolveExactFamilyName({
      baseFamily: config().build.familyName,
      style: config().selection.style,
      ligature: config().selection.ligature,
      width: config().selection.width,
      nerdFont: config().selection.nerdFont,
      cjk: config().selection.cjk,
    }),
  )
  const playgroundHref = createMemo(() => buildHrefWithConfig(buildPlaygroundPath(locale()), config()))

  const previewFontFamily = createMemo(() => {
    const cfg = config()
    const cjkPrefix =
      cfg.selection.cjk !== 'none'
        ? `${cjkFontFamily(CJK_REGION_BY_KEY[cfg.selection.cjk], cfg.selection.width)}, `
        : ''
    const nfPrefix =
      cfg.selection.nerdFont !== 'none'
        ? '"Maple Preview NF", '
        : ''
    return `${nfPrefix}${cjkPrefix}${widthFontFamily(cfg.selection.width)}`
  })

  const updateSelection = (partial: Partial<UnifiedFontConfig['selection']>) => {
    editConfig((prev) => {
      const nextSel = { ...prev.selection, ...partial }
      if (partial.cjk !== undefined && partial.cjk !== 'none') {
        nextSel.nerdFont = 'default'
      }
      if (partial.cjk === 'none' && prev.selection.cjk !== 'none' && partial.nerdFont === undefined) {
        nextSel.nerdFont = 'none'
      }
      const preserveNoNfWithCjk = nextSel.cjk !== 'none' && nextSel.nerdFont === 'none'
      const normalized = normalizeArchiveSelection({
        width: nextSel.width,
        format: prev.build.format,
        hinted: prev.build.hinted,
        cjk: nextSel.cjk,
        nerdFont: preserveNoNfWithCjk ? 'default' : nextSel.nerdFont,
      })
      return {
        ...prev,
        selection: {
          ...nextSel,
          nerdFont: preserveNoNfWithCjk ? 'none' : normalized.nerdFont,
        },
        build: {
          ...prev.build,
          format: normalized.format,
          hinted: normalized.hinted,
        },
      }
    })
  }

  const updateBuild = (partial: Partial<UnifiedFontConfig['build']>) => {
    editConfig((prev) => {
      const nextBuild = { ...prev.build, ...partial }
      const preserveNoNfWithCjk = prev.selection.cjk !== 'none' && prev.selection.nerdFont === 'none'
      const normalized = normalizeArchiveSelection({
        width: prev.selection.width,
        format: nextBuild.format,
        hinted: nextBuild.hinted,
        cjk: prev.selection.cjk,
        nerdFont: preserveNoNfWithCjk ? 'default' : prev.selection.nerdFont,
      })
      return {
        ...prev,
        build: {
          ...nextBuild,
          format: normalized.format,
          hinted: normalized.hinted,
        },
      }
    })
  }

  const handleShare = async () => {
    if (typeof window === 'undefined') return
    const params = serializeFontConfigToParams(config())
    params.set('step', 'get')
    const url = `${window.location.origin}${window.location.pathname}?${params.toString()}`
    await copyText('share', url)
  }

  const resetConfig = () => {
    setConfig(getRecommendedConfig(locale()))
    if (location.search) rememberChoice(null, 'welcome')
    setPreviewLockedByUser(false)
    goToStep('welcome', false)
  }

  const calcCols = (emRatio: number, fontSizePx = 13) =>
    Math.max(12, Math.floor(widthMeasurePx() / (fontSizePx * emRatio)))

  const sizeLabel = createMemo(() => formatFileSize(plan().prebuilt.sizeBytes))

  const stepLabel = (id: ChooseStepId) => {
    switch (id) {
      case 'welcome':
        return t('choose.stepWelcome')
      case 'format':
        return t('choose.stepFormat')
      case 'style':
        return t('choose.stepStyle')
      case 'width':
        return t('choose.stepWidth')
      case 'language':
        return t('choose.stepLanguage')
      case 'icons':
        return t('choose.stepIcons')
      case 'get':
        return t('choose.stepGet')
    }
  }

  const formatLabel = (fmt: ExportFontFormat, hinted: boolean) => {
    if (fmt === 'ttf') return hinted ? t('choose.ttfHinted') : t('choose.ttfUnhinted')
    if (fmt === 'variable') return t('choose.variable')
    if (fmt === 'otf') return 'OTF'
    return 'WOFF2'
  }

  const handleSelectPreviewMode = (nextMode: PreviewMode) => {
    setPreviewLockedByUser(true)
    setPreviewMode(nextMode)
  }

  return (
    <section class="flex h-full min-h-0 w-full flex-col overflow-hidden px-5 pt-4 pb-0 sm:px-6 lg:(px-7 py-4)">
      <Stepper.Root
        value={step()}
        onValueChange={(value) => {
          const next = String(value) as ChooseStepId
          if (STEPS.includes(next)) {
            goToStep(next)
          }
        }}
        class="flex min-h-0 w-full flex-1 flex-col gap-3 lg:gap-4"
      >
        {/* Stepper bar */}
        <div class="flex shrink-0 items-center justify-between gap-2 border-b border-border pb-3 lg:gap-4">
          <Stepper.List
            aria-label={t('choose.stepsAria')}
            class="no-scrollbar flex min-w-0 flex-1 items-center overflow-x-auto lg:flex-none lg:gap-0.5"
          >
            <For each={STEPS}>
              {(id, idx) => (
                <Stepper.Item value={id} class="group flex shrink-0 items-center">
                  <Stepper.Trigger
                    aria-label={stepLabel(id)}
                    title={stepLabel(id)}
                    class="flex shrink-0 cursor-pointer items-center gap-1 rounded-full px-0.5 py-1 font-mono text-xs text-muted outline-none transition-colors group-first:pl-0 hover:text-ink focus-visible:(outline-2 outline-accent outline-offset-2) data-[active]:(font-semibold text-ink) data-[status=completed]:text-ink lg:(gap-1.5 px-1.5)"
                  >
                    <Stepper.Indicator class="flex size-5 shrink-0 items-center justify-center rounded-full border border-border-strong bg-bg font-mono text-xs font-medium leading-none tabular-nums text-muted transition-colors duration-200 group-data-[active]:(border-cta-bg bg-cta-bg text-cta-ink) group-data-[status=completed]:(border-accent/50 bg-accent-soft text-accent-ink)">
                      {idx() < stepIndex() ? (
                        <span class="i-lucide-check text-xs" />
                      ) : (
                        idx()
                      )}
                    </Stepper.Indicator>
                    <Stepper.Title class="hidden whitespace-nowrap group-data-[active]:inline lg:inline">
                      {stepLabel(id)}
                    </Stepper.Title>
                  </Stepper.Trigger>
                  <Show when={idx() < STEPS.length - 1}>
                    <Stepper.Separator class="h-[1px] w-1.5 shrink-0 bg-border transition-colors duration-250 data-[status=completed]:bg-accent/60 sm:w-2.5 lg:(mx-0.5 w-3.5)" />
                  </Show>
                </Stepper.Item>
              )}
            </For>
          </Stepper.List>

          <div class="flex shrink-0 items-center gap-1 font-mono text-xs lg:gap-3">
            <button
              type="button"
              onClick={resetConfig}
              aria-label={t('choose.restart')}
              title={t('choose.restart')}
              class="inline-flex size-7 cursor-pointer items-center justify-center gap-1 rounded-full text-muted transition-colors hover:(bg-surface text-ink) lg:(size-auto min-h-8 rounded-none px-0 hover:bg-transparent)"
            >
              <span class="i-lucide-rotate-ccw shrink-0 text-sm lg:text-xs" />
              <span class="hidden lg:inline">{t('choose.restart')}</span>
            </button>
            <button
              type="button"
              onClick={handleShare}
              aria-label={copiedKey() === 'share' ? t('playground.sharedBtn') : t('playground.shareBtn')}
              title={copiedKey() === 'share' ? t('playground.sharedBtn') : t('playground.shareBtn')}
              class="inline-flex size-7 cursor-pointer items-center justify-center gap-1 rounded-full text-muted transition-colors hover:(bg-surface text-ink) lg:(size-auto min-h-8 rounded-none px-0 hover:bg-transparent)"
            >
              <span
                class={
                  copiedKey() === 'share'
                    ? 'i-lucide-check shrink-0 text-sm text-accent-alt lg:text-xs'
                    : 'i-lucide-link shrink-0 text-sm lg:text-xs'
                }
              />
              <span class="hidden lg:inline">
                {copiedKey() === 'share' ? t('playground.sharedBtn') : t('playground.shareBtn')}
              </span>
            </button>
          </div>
        </div>

        {/* Scrollable body on mobile; 2-column desktop split */}
        <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
        <div
          ref={mobileScrollEl}
          class="-mx-5 min-h-0 flex-1 overflow-y-auto px-5 pb-5 sm:(-mx-6 px-6) lg:(mx-0 grid grid-cols-[minmax(0,1.08fr)_minmax(0,0.92fr)] items-stretch gap-8 overflow-hidden px-0 pb-0)"
        >
          {/* Mobile preview dialog trigger */}
          <div class="mb-5 lg:hidden">
            <button
              type="button"
              onClick={() => setMobilePreviewOpen(true)}
              class="flex w-full cursor-pointer items-center justify-between gap-3 rounded-md border border-border bg-surface px-4 py-3 font-mono text-xs text-ink transition-colors hover:border-border-strong"
            >
              <span class="truncate font-semibold">
                {t('choose.preview')} · {exactFamily()}
              </span>
              <span class="i-lucide-eye shrink-0 text-sm text-muted" />
            </button>
            <DialogRoot open={mobilePreviewOpen()} onOpenChange={setMobilePreviewOpen}>
              <DialogContent
                title={`${t('choose.preview')} · ${exactFamily()}`}
                size="export"
                class="dialog-max-h flex flex-col overflow-hidden"
              >
                <div class="-mx-4 -mb-4 flex min-h-0 flex-1 flex-col overflow-hidden sm:-mx-6 sm:-mb-6">
                  <ChooseLivePreview
                    mode={previewMode()}
                    onSelectMode={handleSelectPreviewMode}
                    config={config()}
                    previewFontFamily={previewFontFamily()}
                    featureSettings={featureSettings()}
                    fontSizePx={previewFontSize()}
                    onFontSizeChange={setPreviewFontSize}
                    fontWeight={previewWeight()}
                    onFontWeightChange={setPreviewWeight}
                    compareDefault={compareDefault()}
                    onCompareDefaultChange={setCompareDefault}
                    archiveName={plan().prebuilt.archiveName}
                    channel={plan().prebuilt.channel}
                    releaseTag={plan().prebuilt.releaseTag}
                    sizeLabel={sizeLabel()}
                    formatLabel={formatLabel(config().build.format, config().build.hinted)}
                    githubUrl={plan().prebuilt.githubUrl}
                    downloadable={downloadable()}
                    showInlineDownload={downloadable() && step() !== 'welcome' && step() !== 'get'}
                    inDialog
                  />
                </div>
              </DialogContent>
            </DialogRoot>
          </div>

          {/* Left: conversational step panel */}
          <div class="flex min-w-0 flex-col lg:min-h-0">
            <div class="-ml-5 min-h-0 flex-1 pl-5 lg:overflow-y-auto lg:pr-2"><div ref={stepBody} class="flow-root">
            {/* Step 0: Welcome */}
            <Stepper.Content value="welcome" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-3">
                  <p class="section-eyebrow">
                    <span>{t('choose.eyebrow')}</span>
                  </p>
                  <h1 class="section-title mt-0 text-[clamp(2rem,3.6vw,2.7rem)]">
                    {t('choose.welcomeTitle')}
                  </h1>
                </div>

                {/* Three vertically stacked cards: full recommended, lightweight Latin, and custom stepper */}
                <div class="flex flex-col gap-3">
                  <For each={welcomeCards()}>
                    {(card) => (
                      <div
                        class={[
                          'specimen-card flex flex-col gap-3.5 p-4.5 sm:flex-row sm:items-center sm:justify-between sm:gap-5',
                          card.primary
                            ? 'border-accent/45 bg-surface-elevated'
                            : 'border-border bg-surface/90',
                        ]}
                      >
                        <div class="min-w-0 space-y-1.5">
                          <div class="flex flex-wrap items-center gap-2">
                            <h2 class="m-0 font-mono text-lg font-bold tracking-tight text-ink">
                              {card.family}
                            </h2>
                            <span
                              class={[
                                'rounded-full px-2 py-0.5 font-mono text-xs font-semibold uppercase tracking-wider',
                                card.primary
                                  ? 'bg-accent-soft text-accent-ink'
                                  : 'bg-accent-alt-soft text-accent-alt',
                              ]}
                            >
                              {card.badge}
                            </span>
                          </div>
                          <p class="m-0 font-mono text-xs font-light leading-normal text-muted">
                            {card.reason}
                          </p>
                          <p class="m-0 truncate font-mono text-xs tabular-nums text-subtle">
                            {card.plan.prebuilt.archiveName} · {card.plan.prebuilt.releaseTag}
                            {card.sizeLabel ? ` · ${card.sizeLabel}` : ''}
                          </p>
                        </div>

                        <a
                          href={card.plan.prebuilt.githubUrl}
                          target="_blank"
                          rel="noreferrer"
                          class={[
                            card.primary ? 'pill-primary' : 'pill-accent-alt',
                            'h-9 w-full shrink-0 justify-center px-4 text-xs sm:w-auto',
                          ]}
                        >
                          <span class="i-lucide-download text-sm" />
                          <span>{t('choose.downloadZip')}</span>
                        </a>
                      </div>
                    )}
                  </For>

                  <div class="specimen-card flex flex-col gap-3.5 border-border bg-surface/90 p-4.5 sm:flex-row sm:items-center sm:justify-between sm:gap-5">
                    <div class="min-w-0 flex items-center gap-2">
                      <h2 class="m-0 font-mono text-lg font-bold tracking-tight text-ink">
                        {t('choose.configureBtn')}
                      </h2>
                      <span class="i-lucide-sliders-horizontal shrink-0 text-sm text-muted" />
                    </div>

                    <button
                      type="button"
                      onClick={() => goToStep('format')}
                      class="pill-secondary h-9 w-full shrink-0 cursor-pointer justify-center px-4 text-xs sm:w-auto"
                    >
                      <span>{t('choose.nextBtn')}</span>
                      <span class="i-lucide-arrow-right text-sm" />
                    </button>
                  </div>
                </div>

                <div class="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 font-mono text-xs text-muted">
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

                <SponsorCard />
              </div>
            </Stepper.Content>

            {/* Step 1: Format (vertically stacked options) */}
            <Stepper.Content value="format" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                <h2 class="section-title mt-0">{t('choose.formatQuestion')}</h2>

                <div class="flex flex-col gap-2.5">
                  <For
                    each={
                      [
                        {
                          fmt: 'ttf' as const,
                          hinted: false,
                          desc: t('choose.staticOptionDesc'),
                          recommended: true,
                        },
                        {
                          fmt: 'ttf' as const,
                          hinted: true,
                          desc: t('choose.formatHintedDesc'),
                          recommended: false,
                        },
                        {
                          fmt: 'variable' as const,
                          hinted: false,
                          desc: t('choose.variableOptionDesc'),
                          recommended: false,
                        },
                        {
                          fmt: 'otf' as const,
                          hinted: false,
                          desc: t('choose.formatOtfDesc'),
                          recommended: false,
                        },
                        {
                          fmt: 'woff2' as const,
                          hinted: false,
                          desc: t('choose.formatWoff2Desc'),
                          recommended: false,
                        },
                      ] as const
                    }
                  >
                    {(opt) => {
                      const disabled = () =>
                        opt.fmt === 'ttf' && opt.hinted
                          ? !isHintedAllowed(
                              config().selection.cjk,
                              config().selection.nerdFont,
                              'ttf',
                              config().selection.width,
                            )
                          : !isFormatAllowed(
                              opt.fmt,
                              config().selection.cjk,
                              config().selection.nerdFont,
                              config().selection.width,
                            )
                      const disabledReason = () => {
                        if (opt.fmt === 'variable') return t('choose.compactWidthNoVariableNote')
                        if (opt.fmt === 'otf' || opt.fmt === 'woff2') return t('choose.formatLatinOnlyNote')
                        return t('choose.compactWidthLimitsNote')
                      }
                      const active = () =>
                        !disabled() &&
                        config().build.format === opt.fmt &&
                        (opt.fmt !== 'ttf' || config().build.hinted === opt.hinted)
                      const buttonEl = (
                        <button
                          type="button"
                          disabled={disabled()}
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => {
                            if (!disabled()) updateBuild({ format: opt.fmt, hinted: opt.hinted })
                          }}
                          class={[
                            'flex w-full items-center justify-between gap-4 rounded-md border px-4 py-3.5 text-left transition-colors',
                            disabled()
                              ? 'cursor-not-allowed border-dashed border-border bg-surface/45 opacity-55'
                              : active()
                                ? 'cursor-pointer border-accent bg-accent/8'
                                : 'cursor-pointer border-border bg-surface hover:border-border-strong',
                          ]}
                        >
                          <div class="min-w-0 space-y-1">
                            <div class="flex flex-wrap items-center gap-2">
                              <span class="font-mono text-sm font-bold text-ink">
                                {formatLabel(opt.fmt, opt.hinted)}
                              </span>
                              <Show when={opt.recommended}>
                                <span class="rounded-full bg-accent-alt-soft px-2 py-0.5 font-mono text-xs font-semibold uppercase text-accent-alt">
                                  {t('choose.recommendedBadge')}
                                </span>
                              </Show>
                            </div>
                            <p class="m-0 font-mono text-xs font-light text-muted">
                              {opt.desc}
                            </p>
                          </div>
                          <span
                            class={[
                              'size-4 shrink-0 rounded-full border',
                              active()
                                ? 'border-accent bg-accent'
                                : 'border-border-strong',
                            ]}
                          />
                        </button>
                      )
                      return (
                        <Show when={disabled()} fallback={buttonEl}>
                          <Tooltip>
                            <div class="relative">
                              {buttonEl}
                              <TooltipTrigger
                                type="button"
                                aria-label={disabledReason()}
                                class="absolute inset-0 cursor-help rounded-md bg-transparent"
                              />
                            </div>
                            <TooltipContent>{disabledReason()}</TooltipContent>
                          </Tooltip>
                        </Show>
                      )
                    }}
                  </For>
                </div>
              </div>
            </Stepper.Content>

            {/* Step 2: Style (includes ligatures toggle; no format picker) */}
            <Stepper.Content value="style" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                <h2 class="section-title mt-0">{t('choose.styleQuestion')}</h2>

                <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <For
                    each={
                      [
                        {
                          id: 'default' as const,
                          title: t('choose.defaultStyle'),
                          desc: t('choose.styleDefaultDesc'),
                          settings: '"calt" 1',
                        },
                        {
                          id: 'normal' as const,
                          title: t('choose.normalStyle'),
                          desc: t('choose.styleNormalDesc'),
                          settings: `"calt" 1, ${NORMAL_PRESET_FEATURES.map((id) => `"${id}" 1`).join(', ')}`,
                        },
                      ] as const
                    }
                  >
                    {(opt) => {
                      const active = () => config().selection.style === opt.id
                      return (
                        <div class="relative">
                          <button
                            type="button"
                            aria-pressed={active() ? 'true' : 'false'}
                            onClick={() => updateSelection({ style: opt.id })}
                            class={[
                              'flex h-full w-full cursor-pointer flex-col gap-3 rounded-md border p-5 text-left transition-colors',
                              active()
                                ? 'border-accent bg-accent/8'
                                : 'border-border bg-surface hover:border-border-strong',
                            ]}
                          >
                            <div class="flex items-center justify-between gap-2">
                              <span
                                class={[
                                  'font-mono text-base font-bold text-ink',
                                  { 'pr-8': opt.id === 'normal' },
                                ]}
                              >
                                {opt.title}
                              </span>
                              <span
                                class={[
                                  'size-4 shrink-0 rounded-full border',
                                  active()
                                    ? 'border-accent bg-accent'
                                    : 'border-border-strong',
                                ]}
                              />
                            </div>
                            <div
                              class="space-y-1 rounded-sm bg-bg/80 p-3 font-mono text-lg leading-snug text-ink"
                              style={{ 'font-feature-settings': opt.settings }}
                            >
                              <div>@ $ &amp; % Q 0 7</div>
                              <div class="italic text-accent-ink">a g i l r f</div>
                            </div>
                            <p class="font-mono text-xs font-light leading-relaxed text-muted">
                              {opt.desc}
                            </p>
                          </button>
                          <Show when={opt.id === 'normal'}>
                            <Tooltip>
                              <TooltipTrigger
                                type="button"
                                aria-label={t('choose.normalVsRegularNote')}
                                class="absolute top-5 right-11 inline-flex size-6 cursor-help items-center justify-center rounded-full text-subtle transition-colors hover:(bg-surface-elevated text-ink)"
                              >
                                <span class="i-lucide-help-circle text-sm" />
                              </TooltipTrigger>
                              <TooltipContent>{t('choose.normalVsRegularNote')}</TooltipContent>
                            </Tooltip>
                          </Show>
                        </div>
                      )
                    }}
                  </For>
                </div>

                {/* Ligatures (calt) toggle moved from removed Details step */}
                <div class="flex flex-wrap items-center justify-between gap-4 rounded-md border border-border bg-surface px-5 py-4">
                  <div class="min-w-0 flex-1 space-y-2">
                    <div class="flex items-baseline gap-2">
                      <span class="font-mono text-sm font-bold text-ink">
                        {t('choose.ligaturesLabel')}
                      </span>
                      <span class="font-mono text-xs text-subtle">calt</span>
                    </div>
                    <div class="flex flex-wrap items-center gap-x-3 gap-y-1.5 font-mono text-sm">
                      <span
                        class={[
                          'rounded-xs px-1.5 py-0.5 transition-colors',
                          !config().selection.ligature
                            ? 'bg-bg font-semibold text-ink'
                            : 'text-subtle',
                        ]}
                        style={{
                          'font-feature-settings': '"calt" 0',
                          'font-variant-ligatures': 'none',
                        }}
                      >
                        {'=> -> !== ==='}
                      </span>
                      <span aria-hidden="true" class="text-xs text-subtle">
                        →
                      </span>
                      <span
                        class={[
                          'rounded-xs px-1.5 py-0.5 transition-colors',
                          config().selection.ligature
                            ? 'bg-accent-soft font-semibold text-accent-ink'
                            : 'text-subtle',
                        ]}
                        style={{
                          'font-feature-settings': '"calt" 1',
                          'font-variant-ligatures': 'contextual',
                        }}
                      >
                        {'=> -> !== ==='}
                      </span>
                    </div>
                  </div>
                  <Switch
                    checked={config().selection.ligature}
                    onCheckedChange={(checked) => updateSelection({ ligature: checked })}
                    ariaLabel={t('choose.ligaturesLabel')}
                  />
                </div>
              </div>
            </Stepper.Content>

            {/* Step 3: Width */}
            <Stepper.Content value="width" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <h2 class="section-title mt-0">{t('choose.widthQuestion')}</h2>
                  <Show when={config().selection.width !== 'default'}>
                    <Tooltip>
                      <TooltipTrigger
                        type="button"
                        class="inline-flex cursor-help items-center gap-1 rounded-full border border-accent/40 bg-accent-soft px-2.5 py-0.5 font-mono text-xs text-accent-ink"
                      >
                        <span>{t('choose.compactWidthShortBadge')}</span>
                        <span class="i-lucide-info text-xs" />
                      </TooltipTrigger>
                      <TooltipContent>{t('choose.compactWidthLimitsNote')}</TooltipContent>
                    </Tooltip>
                  </Show>
                </div>

                <div
                  ref={setWidthBoxEl}
                  class="flex flex-col gap-3"
                >
                  <For each={WIDTH_ITEMS}>
                    {(item) => {
                      const active = () => config().selection.width === item.id
                      const label = () =>
                        item.id === 'default'
                          ? t('specimen.widthDefault')
                          : item.id === 'narrow'
                            ? t('specimen.widthNarrow')
                            : t('specimen.widthSlim')
                      const desc = () =>
                        item.id === 'default'
                          ? t('choose.widthDefaultDesc')
                          : item.id === 'narrow'
                            ? t('choose.widthNarrowDesc')
                            : t('choose.widthSlimDesc')
                      return (
                        <button
                          type="button"
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => updateSelection({ width: item.id })}
                          class={[
                            'flex w-full cursor-pointer flex-col gap-2.5 rounded-md border p-4 text-left transition-colors sm:p-5',
                            active()
                              ? 'border-accent bg-accent/8'
                              : 'border-border bg-surface hover:border-border-strong',
                          ]}
                        >
                          <div class="flex items-center justify-between gap-2">
                            <div class="flex min-w-0 flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                              <span class="font-mono text-base font-bold text-ink">
                                {label()}
                              </span>
                              <span class="font-mono text-xs font-light text-muted">
                                {desc()}
                              </span>
                            </div>
                            <div class="flex shrink-0 items-center gap-2.5">
                              <span class="font-mono text-xs font-semibold tabular-nums text-accent-ink">
                                ~{calcCols(item.emRatio)} cols
                              </span>
                              <span
                                class={[
                                  'size-4 shrink-0 rounded-full border',
                                  active()
                                    ? 'border-accent bg-accent'
                                    : 'border-border-strong',
                                ]}
                              />
                            </div>
                          </div>
                          <div
                            class="w-full overflow-hidden whitespace-nowrap rounded-sm bg-bg/80 px-3 py-2 font-mono text-sm leading-relaxed text-ink"
                            style={{ '--ff': widthFontFamily(item.id) }}
                          >
                            {WIDTH_SAMPLE_LINE}
                          </div>
                        </button>
                      )
                    }}
                  </For>
                </div>
              </div>
            </Stepper.Content>

            {/* Step 4: Languages */}
            <Stepper.Content value="language" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                <h2 class="section-title mt-0">{t('choose.langQuestion')}</h2>

                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <For each={LANGUAGE_ITEMS}>
                    {(item) => {
                      const active = () => config().selection.cjk === item.id
                      const font = () =>
                        item.id === 'none'
                          ? widthFontFamily(config().selection.width)
                          : `${cjkFontFamily(CJK_REGION_BY_KEY[item.id], config().selection.width)}, ${widthFontFamily(config().selection.width)}`
                      return (
                        <button
                          type="button"
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => updateSelection({ cjk: item.id })}
                          class={[
                            'flex cursor-pointer flex-col gap-2 rounded-md border p-4 text-left transition-colors',
                            active()
                              ? 'border-accent bg-accent/8'
                              : 'border-border bg-surface hover:border-border-strong',
                          ]}
                        >
                          <div class="flex items-center justify-between gap-2">
                            <span class="font-mono text-sm font-bold text-ink">
                              {item.id === 'none' ? t('choose.latinOnly') : item.label}
                            </span>
                            <span class="font-mono text-xs font-semibold text-subtle">
                              {item.code}
                            </span>
                          </div>
                          <span
                            class="font-mono text-sm text-muted"
                            style={{ '--ff': font() }}
                          >
                            {item.sample}
                          </span>
                        </button>
                      )
                    }}
                  </For>
                </div>
              </div>
            </Stepper.Content>

            {/* Step 5: Icons */}
            <Stepper.Content value="icons" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <h2 class="section-title mt-0">{t('choose.iconsQuestion')}</h2>
                  <Show when={config().selection.cjk !== 'none' && config().selection.nerdFont !== 'none'}>
                    <span class="rounded-full bg-accent-alt-soft px-2.5 py-0.5 font-mono text-xs font-medium text-accent-alt">
                      {t('choose.cjkIncludesNfNote')}
                    </span>
                  </Show>
                </div>

                <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div class="relative">
                    <button
                      type="button"
                      aria-pressed={config().selection.nerdFont === 'none' ? 'true' : 'false'}
                      onClick={() => updateSelection({ nerdFont: 'none' })}
                      class={[
                        'flex h-full w-full cursor-pointer flex-col gap-3 rounded-md border p-5 text-left transition-colors',
                        config().selection.nerdFont === 'none'
                          ? 'border-accent bg-accent/8'
                          : config().selection.cjk !== 'none'
                            ? 'border-dashed border-border-strong bg-surface/65 hover:border-ink/35'
                            : 'border-border bg-surface hover:border-border-strong',
                      ]}
                    >
                      <div class="flex items-center justify-between gap-2">
                        <span class="font-mono text-base font-bold text-ink">
                          {t('choose.iconsOffTitle')}
                        </span>
                        <Show when={config().selection.cjk !== 'none'}>
                          <Tooltip>
                            <TooltipTrigger
                              type="button"
                              aria-label={t('choose.cjkNoNfNote')}
                              class="rounded-full bg-accent-soft px-2 py-0.5 font-mono text-xs font-medium text-accent-ink"
                            >
                              {t('nav.playground')}
                            </TooltipTrigger>
                            <TooltipContent>{t('choose.cjkNoNfNote')}</TooltipContent>
                          </Tooltip>
                        </Show>
                      </div>
                      <div class="overflow-x-auto whitespace-nowrap rounded-sm bg-bg/80 px-3 py-2.5 font-mono text-xs text-ink">
                        maple-font / main / index.ts
                      </div>
                      <p class="font-mono text-xs font-light text-muted">
                        {t('choose.iconsOffDesc')}
                      </p>
                    </button>
                  </div>

                  <button
                    type="button"
                    aria-pressed={config().selection.nerdFont !== 'none' ? 'true' : 'false'}
                    onClick={() =>
                      updateSelection({
                        nerdFont:
                          config().selection.nerdFont === 'none'
                            ? 'default'
                            : config().selection.nerdFont,
                      })
                    }
                    class={[
                      'flex cursor-pointer flex-col gap-3 rounded-md border p-5 text-left transition-colors',
                      config().selection.nerdFont !== 'none'
                        ? 'border-accent bg-accent/8'
                        : 'border-border bg-surface hover:border-border-strong',
                    ]}
                  >
                    <span class="font-mono text-base font-bold text-ink">
                      {t('choose.iconsOnTitle')}
                    </span>
                    <div
                      class="overflow-x-auto whitespace-nowrap rounded-sm bg-bg/80 px-3 py-2.5 font-mono text-xs text-ink"
                      style={{ '--ff': '"Maple Preview NF", "Maple Mono VF", monospace' }}
                    >
                      {'\uf07b maple-font  \uea68 main  \ueae9 index.ts'}
                    </div>
                    <p class="font-mono text-xs font-light text-muted">
                      {t('choose.iconsOnDesc')}
                    </p>
                  </button>
                </div>

                <Show
                  when={
                    config().selection.cjk === 'none' &&
                    config().selection.nerdFont !== 'none'
                  }
                >
                  <div class="flex flex-wrap gap-2">
                    <For
                      each={
                        [
                          { id: 'default' as const, label: `NF (${t('choose.defaultStyle')})` },
                          { id: 'mono' as const, label: 'NF Mono' },
                          { id: 'propo' as const, label: 'NF Propo' },
                        ] as const
                      }
                    >
                      {(v) => {
                        const disabled = () =>
                          !isNerdFontAllowed(
                            v.id,
                            config().selection.cjk,
                            config().selection.width,
                          )
                        const pillBtn = (
                          <button
                            type="button"
                            disabled={disabled()}
                            aria-pressed={config().selection.nerdFont === v.id ? 'true' : 'false'}
                            onClick={() => {
                              if (!disabled()) updateSelection({ nerdFont: v.id })
                            }}
                            class={[
                              'rounded-full border px-3 py-1.5 font-mono text-xs transition-colors',
                              disabled()
                                ? 'cursor-not-allowed border-dashed border-border bg-surface/45 text-subtle opacity-55'
                                : config().selection.nerdFont === v.id
                                  ? 'cursor-pointer border-accent bg-accent-soft font-semibold text-accent-ink'
                                  : 'cursor-pointer border-border bg-surface text-muted hover:text-ink',
                            ]}
                          >
                            {v.label}
                          </button>
                        )
                        return (
                          <Show when={disabled()} fallback={pillBtn}>
                            <Tooltip>
                              <div class="relative inline-block">
                                {pillBtn}
                                <TooltipTrigger
                                  type="button"
                                  aria-label={t('choose.compactWidthNoNfVariantNote')}
                                  class="absolute inset-0 cursor-help rounded-full bg-transparent"
                                />
                              </div>
                              <TooltipContent>{t('choose.compactWidthNoNfVariantNote')}</TooltipContent>
                            </Tooltip>
                          </Show>
                        )
                      }}
                    </For>
                  </div>
                </Show>
              </div>
            </Stepper.Content>

            {/* Step 6: Get It */}
            <Stepper.Content value="get" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                {/* Summary card */}
                <div class="specimen-card space-y-4 p-5">
                  <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div class="min-w-0 space-y-1">
                      <div class="flex flex-wrap items-center gap-2">
                        <h2 class="m-0 font-mono text-[clamp(1.3rem,2.4vw,1.7rem)] font-bold tracking-tight text-ink">
                          {exactFamily()}
                        </h2>
                        <span
                          class={[
                            'rounded-full px-2 py-0.5 font-mono text-xs font-semibold uppercase',
                            plan().prebuilt.channel === 'beta'
                              ? 'bg-accent-soft text-accent-ink'
                              : 'bg-accent-alt-soft text-accent-alt',
                          ]}
                        >
                          {plan().prebuilt.channel === 'beta' ? t('choose.beta') : t('choose.stable')}
                        </span>
                      </div>
                      <p class="m-0 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-mono text-xs tabular-nums text-subtle">
                        <Show when={downloadable()}>
                          <span class="break-all">{plan().prebuilt.archiveName}</span>
                          <span aria-hidden="true">·</span>
                        </Show>
                        <span>{plan().prebuilt.releaseTag}</span>
                        <Show when={downloadable() && sizeLabel()}>
                          <span aria-hidden="true">·</span>
                          <span>{sizeLabel()}</span>
                        </Show>
                      </p>
                    </div>

                    <a
                      href={downloadable() ? plan().prebuilt.githubUrl : playgroundHref()}
                      target={downloadable() ? '_blank' : undefined}
                      rel="noreferrer"
                      class="pill-primary h-9 shrink-0 justify-center px-4 text-xs"
                    >
                      <span class={downloadable() ? 'i-lucide-download text-sm' : 'i-lucide-sliders-horizontal text-sm'} />
                      <span>{downloadable() ? t('choose.downloadNow') : t('choose.openInPlayground')}</span>
                    </a>
                  </div>

                  {/* Clean key-value spec grid */}
                  <dl class="m-0 grid grid-cols-2 gap-x-5 gap-y-2 border-t border-border pt-3.5 font-mono text-xs sm:grid-cols-3">
                    <div class="space-y-0.5">
                      <dt class="text-xs text-subtle">{t('choose.stepStyle')}</dt>
                      <dd class="m-0 font-medium text-ink">
                        {config().selection.style === 'normal' ? t('choose.normalStyle') : t('choose.defaultStyle')}
                      </dd>
                    </div>
                    <div class="space-y-0.5">
                      <dt class="text-xs text-subtle">{t('choose.stepWidth')}</dt>
                      <dd class="m-0 font-medium text-ink">
                        {config().selection.width === 'default' ? t('specimen.widthDefault') : config().selection.width === 'narrow' ? t('specimen.widthNarrow') : t('specimen.widthSlim')}
                      </dd>
                    </div>
                    <div class="space-y-0.5">
                      <dt class="text-xs text-subtle">{t('choose.stepLanguage')}</dt>
                      <dd class="m-0 font-medium text-ink">
                        {config().selection.cjk === 'none' ? t('choose.latinOnly') : config().selection.cjk.toUpperCase()}
                      </dd>
                    </div>
                    <div class="space-y-0.5">
                      <dt class="text-xs text-subtle">{t('choose.stepIcons')}</dt>
                      <dd class="m-0 font-medium text-ink">
                        {config().selection.nerdFont === 'none' ? t('choose.noIcons') : config().selection.nerdFont === 'default' ? 'NF' : `NF ${config().selection.nerdFont}`}
                      </dd>
                    </div>
                    <div class="col-span-2 space-y-0.5 sm:col-span-1">
                      <dt class="text-xs text-subtle">{t('playground.format')}</dt>
                      <dd class="m-0 font-medium text-ink">
                        {formatLabel(config().build.format, config().build.hinted)}
                      </dd>
                    </div>
                  </dl>

                  <Show when={!downloadable()}>
                    <div class="rounded-md border border-accent/40 bg-accent/7 px-3.5 py-2.5 font-mono text-xs text-ink">
                      {t('choose.noPrebuiltMatchNote')}
                    </div>
                  </Show>

                  <Show when={downloadable() && plan().remainingFeatures.length > 0}>
                    <div class="rounded-md border border-accent/35 bg-accent/7 px-3.5 py-2.5 font-mono text-xs text-ink">
                      {t('choose.extraFeaturesNote').replace('{list}', plan().remainingFeatures.join(', '))}
                    </div>
                  </Show>
                </div>

                {/* Delivery tabs */}
                <TabsRoot
                  value={getTab() === 'package' && !recipes().length ? 'download' : getTab()}
                  onValueChange={(v) => setGetTab(v as GetTab)}
                  class="space-y-4"
                >
                  <div class="no-scrollbar min-w-0 max-w-full overflow-x-auto">
                    <PillTabsList>
                      <PillTab value="download">{t('choose.tabDownload')}</PillTab>
                      <Show when={recipes().length > 0}>
                        <PillTab value="package">{t('choose.tabPackage')}</PillTab>
                      </Show>
                      <PillTab value="apps">{t('choose.tabApps')}</PillTab>
                      <PillTab value="manual">{t('choose.tabManual')}</PillTab>
                    </PillTabsList>
                  </div>

                  <TabsPanel value="download" class="space-y-4 [[hidden]]:hidden">
                    {/* Inline format selector */}
                    <div class="space-y-2.5 rounded-md border border-border bg-surface/80 p-4">
                      <div class="flex flex-wrap items-center justify-between gap-2">
                        <span class="font-mono text-xs font-semibold text-ink">
                          {t('choose.advancedFormatTitle')}
                        </span>
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            aria-label={t('choose.formatConstraintHint')}
                            class="inline-flex cursor-help items-center gap-1 font-mono text-xs text-subtle hover:text-ink"
                          >
                            <span class="i-lucide-help-circle text-sm" />
                          </TooltipTrigger>
                          <TooltipContent>
                            {config().selection.width !== 'default'
                              ? t('choose.compactWidthLimitsNote')
                              : t('choose.formatConstraintHint')}
                          </TooltipContent>
                        </Tooltip>
                      </div>
                      <div class="flex flex-wrap gap-2">
                        <For
                          each={
                            (
                              [
                                { fmt: 'ttf', hinted: false },
                                { fmt: 'ttf', hinted: true },
                                { fmt: 'variable', hinted: false },
                                { fmt: 'otf', hinted: false },
                                { fmt: 'woff2', hinted: false },
                              ] as const
                            ).filter(
                              (opt) =>
                                opt.fmt === 'ttf' ||
                                opt.fmt === 'variable' ||
                                isFormatAllowed(
                                  opt.fmt,
                                  config().selection.cjk,
                                  config().selection.nerdFont,
                                  config().selection.width,
                                ),
                            )
                          }
                        >
                          {(opt) => {
                            const disabled = () =>
                              opt.fmt === 'ttf' && opt.hinted
                                ? !isHintedAllowed(
                                    config().selection.cjk,
                                    config().selection.nerdFont,
                                    'ttf',
                                    config().selection.width,
                                  )
                                : !isFormatAllowed(
                                    opt.fmt,
                                    config().selection.cjk,
                                    config().selection.nerdFont,
                                    config().selection.width,
                                  )
                            const active = () =>
                              !disabled() &&
                              config().build.format === opt.fmt &&
                              (opt.fmt !== 'ttf' || config().build.hinted === opt.hinted)
                            return (
                              <button
                                type="button"
                                disabled={disabled()}
                                aria-pressed={active() ? 'true' : 'false'}
                                onClick={() => {
                                  if (!disabled()) updateBuild({ format: opt.fmt, hinted: opt.hinted })
                                }}
                                class={[
                                  'rounded-full border px-3 py-1.5 font-mono text-xs transition-colors',
                                  disabled()
                                    ? 'cursor-not-allowed border-dashed border-border bg-surface/45 text-subtle opacity-55'
                                    : active()
                                      ? 'cursor-pointer border-accent bg-accent-soft font-semibold text-accent-ink'
                                      : 'cursor-pointer border-border bg-bg text-muted hover:text-ink',
                                ]}
                              >
                                {formatLabel(opt.fmt, opt.hinted)}
                              </button>
                            )
                          }}
                        </For>
                      </div>
                    </div>

                    {/* Secondary Playground CTA row */}
                    <Show when={downloadable()}>
                      <div class="flex flex-col gap-3 rounded-md border border-border bg-surface/65 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
                        <p class="m-0 font-mono text-xs text-muted">
                          {t('choose.playgroundRowDesc')}
                        </p>
                        <a href={playgroundHref()} class="pill-accent-alt h-8 shrink-0 justify-center px-3.5 text-xs">
                          <span class="i-lucide-sliders-horizontal text-sm" />
                          <span>{t('choose.openInPlayground')}</span>
                        </a>
                      </div>
                    </Show>
                  </TabsPanel>

                  <TabsPanel value="package" class="grid grid-cols-1 gap-2.5 sm:grid-cols-2 [[hidden]]:hidden">
                    <For each={recipes()}>
                      {(recipe) => (
                        <div class="flex flex-col justify-between gap-2.5 rounded-md border border-border bg-surface p-3.5">
                          <div class="min-w-0 space-y-1.5">
                            <div class="flex items-center justify-between gap-2 font-mono text-xs">
                              <span class="flex items-baseline gap-2">
                                <span class="font-semibold text-ink">{recipe.label}</span>
                                <span class="text-subtle">{recipe.platform}</span>
                              </span>
                              <button
                                type="button"
                                onClick={() => copyText(recipe.id, recipe.command)}
                                class="inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border-strong bg-surface-elevated px-2.5 font-mono text-xs text-ink"
                              >
                                <span
                                  class={
                                    copiedKey() === recipe.id
                                      ? 'i-lucide-check text-xs text-accent-alt'
                                      : 'i-lucide-copy text-xs'
                                  }
                                />
                                <span>
                                  {copiedKey() === recipe.id
                                    ? t('install.copiedBtn')
                                    : t('install.copyBtn')}
                                </span>
                              </button>
                            </div>
                            <pre class="m-0 overflow-x-auto font-mono text-xs text-ink">
                              <code>{recipe.command}</code>
                            </pre>
                          </div>
                        </div>
                      )}
                    </For>
                  </TabsPanel>

                  <TabsPanel value="apps" class="[[hidden]]:hidden">
                    <AppConfigCard config={config()} />
                  </TabsPanel>

                  <TabsPanel value="manual" class="space-y-3 [[hidden]]:hidden">
                    <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div class="rounded-md border border-border bg-surface p-4 space-y-1.5">
                        <h4 class="font-mono text-sm font-bold text-ink">macOS</h4>
                        <p class="font-mono text-xs font-light leading-relaxed text-muted">
                          {t('choose.manualMac')}
                        </p>
                      </div>
                      <div class="rounded-md border border-border bg-surface p-4 space-y-1.5">
                        <h4 class="font-mono text-sm font-bold text-ink">Windows</h4>
                        <p class="font-mono text-xs font-light leading-relaxed text-muted">
                          {t('choose.manualWin')}
                        </p>
                      </div>
                      <div class="rounded-md border border-border bg-surface p-4 space-y-1.5">
                        <h4 class="font-mono text-sm font-bold text-ink">Linux</h4>
                        <p class="font-mono text-xs font-light leading-relaxed text-muted">
                          {t('choose.manualLinux')}
                        </p>
                      </div>
                    </div>
                  </TabsPanel>
                </TabsRoot>

                <SponsorCard />
              </div>
            </Stepper.Content>

            </div></div>
            {/* Desktop step navigator */}
            <Show when={step() !== 'welcome'}>
              <div class="mt-4 hidden shrink-0 items-center justify-between gap-3 border-t border-border pt-4 lg:flex">
                <StepNavigator
                  step={step()}
                  prevLabel={t('choose.prevBtn')}
                  skipLabel={t('choose.skipToGet')}
                  nextLabel={step() === 'welcome' ? t('choose.configureBtn') : t('choose.nextBtn')}
                  onSkipToGet={() => goToStep('get')}
                />
              </div>
            </Show>
          </div>

          {/* Right: full-height live preview on desktop */}
          <div class="hidden lg:flex lg:min-h-0 lg:flex-col">
            <ChooseLivePreview
              mode={previewMode()}
              onSelectMode={handleSelectPreviewMode}
              config={config()}
              previewFontFamily={previewFontFamily()}
              featureSettings={featureSettings()}
              fontSizePx={previewFontSize()}
              onFontSizeChange={setPreviewFontSize}
              fontWeight={previewWeight()}
              onFontWeightChange={setPreviewWeight}
              compareDefault={compareDefault()}
              onCompareDefaultChange={setCompareDefault}
              archiveName={plan().prebuilt.archiveName}
              channel={plan().prebuilt.channel}
              releaseTag={plan().prebuilt.releaseTag}
              sizeLabel={sizeLabel()}
              formatLabel={formatLabel(config().build.format, config().build.hinted)}
              githubUrl={plan().prebuilt.githubUrl}
              downloadable={downloadable()}
              showInlineDownload={downloadable() && step() !== 'welcome' && step() !== 'get'}
            />
          </div>
        </div>

        {/* Mobile fixed bottom navigator (outside scroll body) */}
        <Show when={step() !== 'welcome'}>
          <div class="-mx-5 flex shrink-0 items-center justify-between gap-3 border-t border-border bg-bg/95 px-5 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur-md sm:(-mx-6 px-6) lg:hidden">
            <StepNavigator
              step={step()}
              prevLabel={t('choose.prevBtn')}
              skipLabel={t('choose.skipToGet')}
              nextLabel={step() === 'welcome' ? t('choose.configureBtn') : t('choose.nextBtn')}
              onSkipToGet={() => goToStep('get')}
            />
          </div>
        </Show>
        </div>
      </Stepper.Root>
    </section>
  )
}
