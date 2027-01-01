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
import { buildDownloadPath, buildPlaygroundPath, useI18n } from '../../i18n'
import { resolveAcquisitionPlan } from '../../lib/acquisition'
import { createCopyFeedback } from '../../lib/clipboard'
import {
  buildEffectiveFeatureSet,
  buildPlaygroundHrefWithConfig,
  fontConfigQuery,
  getRecommendedConfig,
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
  resolveEffectiveSelectionWithPreference,
  resolveExactFamilyName,
  type SelectionPreference,
} from '../../lib/release-matrix'
import { DialogContent, DialogRoot, Switch, Tooltip, TooltipContent, TooltipTrigger } from '../ui'
import { ChooseLivePreview } from './ChooseLivePreview'
import { ChooseReceiptCard } from './ChooseReceiptCard'
import { SponsorCard } from './DownloadView'
import { NF_VARIANT_ROWS, NfVariantDetails, NfVariantSpecimen } from '../NfVariantRows'
import {
  type ChooseStepId,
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
        <Show when={props.step !== 'get'}>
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

function RadioCheck(props: { active: boolean }): JSX.Element {
  return (
    <span
      aria-hidden="true"
      class={[
        'inline-flex size-4 shrink-0 items-center justify-center rounded-full border text-cta-ink transition-[background-color,border-color] duration-150',
        props.active
          ? 'border-accent-alt bg-accent-alt'
          : 'border-border-strong bg-transparent',
      ]}
    >
      <span
        class={[
          'i-lucide-check text-[10px] leading-none transition-[opacity,transform] duration-150',
          props.active ? 'scale-100 opacity-100' : 'scale-75 opacity-0',
        ]}
      />
    </span>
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
  const explicitStep = createMemo<ChooseStepId | null>(() => {
    if (!hydrated()) return null
    const raw = new URLSearchParams(location.search).get('step') as ChooseStepId | null
    return raw && STEPS.includes(raw) ? raw : null
  })
  const urlStep = createMemo<ChooseStepId>(() => {
    const exp = explicitStep()
    if (exp) return exp
    return query() ? 'get' : 'format'
  })
  const [step, setStep] = createSignal<ChooseStepId>(() => urlStep())
  const [direction, setDirection] = createSignal<'none' | 'forward' | 'backward'>('none')
  const [config, setConfig] = createSignal<UnifiedFontConfig>(() =>
    query() ? parseFontConfigFromParams(new URLSearchParams(query()), getRecommendedConfig('en')) : getRecommendedConfig(locale()),
  )
  const [preference, setPreference] = createSignal<SelectionPreference>(() => ({
    format: config().build.format,
    hinted: config().build.hinted,
    nerdFont: config().selection.nerdFont,
  }))
  const [previewMode, setPreviewMode] = createSignal<PreviewMode>('code')
  const [previewLockedByUser, setPreviewLockedByUser] = createSignal(false)
  const [nfDetailsOpen, setNfDetailsOpen] = createSignal(false)
  const [previewFontSize, setPreviewFontSize] = createSignal(() => config().preview.fontSize)
  const [previewWeight, setPreviewWeight] = createSignal(() => config().preview.weight)
  const [compareDefault, setCompareDefault] = createSignal(false)
  const [mobilePreviewOpen, setMobilePreviewOpen] = createSignal(false)
  const { copiedKey, copy: copyText } = createCopyFeedback(1600)
  const [widthMeasurePx, setWidthMeasurePx] = createSignal(420)
  const [widthBoxEl, setWidthBoxEl] = createSignal<HTMLDivElement | undefined>()
  const [stepBodyEl, setStepBodyEl] = createSignal<HTMLDivElement | undefined>()
  let mobileScrollEl: HTMLDivElement | undefined

  createEffect(
    () => stepBodyEl(),
    (body) => {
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
    },
  )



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
      else setPreviewMode('code')
    }
  }

  const handlePreviewFontSizeChange = (val: number) => {
    setPreviewFontSize(val)
    editConfig((prev) => ({ ...prev, preview: { ...prev.preview, fontSize: val } }))
  }

  const handlePreviewWeightChange = (val: number) => {
    setPreviewWeight(val)
    editConfig((prev) => ({ ...prev, preview: { ...prev.preview, weight: val } }))
  }

  const stepIndex = createMemo(() => STEPS.indexOf(step()))
  const plan = createMemo(() => resolveAcquisitionPlan(config()))
  const downloadable = createMemo(() => plan().mode === 'prebuilt' || plan().mode === 'app-config')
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
  const playgroundHref = createMemo(() =>
    buildPlaygroundHrefWithConfig(buildPlaygroundPath(locale()), config(), 'build'),
  )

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
    const prevPref = preference()
    const nextPref: SelectionPreference =
      partial.nerdFont !== undefined ? { ...prevPref, nerdFont: partial.nerdFont } : prevPref
    if (partial.nerdFont !== undefined) {
      setPreference(nextPref)
    }

    editConfig((prev) => {
      const nextSel = { ...prev.selection, ...partial }
      if (partial.cjk !== undefined && partial.cjk !== 'none') {
        nextSel.nerdFont = 'default'
      }
      if (partial.cjk === 'none' && prev.selection.cjk !== 'none' && partial.nerdFont === undefined) {
        nextSel.nerdFont = prevPref.nerdFont === 'none' ? 'none' : prevPref.nerdFont
      }
      const preserveNoNfWithCjk = nextSel.cjk !== 'none' && nextSel.nerdFont === 'none'
      const effective = resolveEffectiveSelectionWithPreference(
        nextPref,
        {
          width: nextSel.width,
          cjk: nextSel.cjk,
          nerdFont: preserveNoNfWithCjk ? 'default' : nextSel.nerdFont,
        },
        false,
      )
      return {
        ...prev,
        selection: {
          ...nextSel,
          nerdFont: preserveNoNfWithCjk ? 'none' : effective.nerdFont,
        },
        build: {
          ...prev.build,
          format: effective.format,
          hinted: effective.hinted,
        },
      }
    })
  }

  const updateBuild = (partial: Partial<UnifiedFontConfig['build']>) => {
    const prevPref = preference()
    const nextPref: SelectionPreference = {
      format: partial.format ?? prevPref.format,
      hinted: partial.hinted ?? prevPref.hinted,
      nerdFont: prevPref.nerdFont,
    }
    if (partial.format !== undefined || partial.hinted !== undefined) {
      setPreference(nextPref)
    }

    editConfig((prev) => {
      const nextBuild = { ...prev.build, ...partial }
      // OTF and WOFF2 are only published for Latin-only, icon-free archives; selecting them
      // explicitly clears incompatible CJK/icon defaults so step 1 is never dead-locked.
      const nextSel =
        partial.format === 'otf' || partial.format === 'woff2'
          ? { ...prev.selection, cjk: 'none' as const, nerdFont: 'none' as const }
          : prev.selection
      const preserveNoNfWithCjk = nextSel.cjk !== 'none' && nextSel.nerdFont === 'none'
      const effective = resolveEffectiveSelectionWithPreference(
        {
          format: nextBuild.format,
          hinted: nextBuild.hinted,
          nerdFont: preserveNoNfWithCjk ? 'default' : nextSel.nerdFont,
        },
        {
          width: nextSel.width,
          cjk: nextSel.cjk,
          nerdFont: preserveNoNfWithCjk ? 'default' : nextSel.nerdFont,
        },
        false,
      )
      return {
        ...prev,
        selection: nextSel,
        build: {
          ...nextBuild,
          format: effective.format,
          hinted: effective.hinted,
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
    const rec = getRecommendedConfig(locale())
    setConfig(rec)
    setPreference({
      format: rec.build.format,
      hinted: rec.build.hinted,
      nerdFont: rec.selection.nerdFont,
    })
    if (location.search) rememberChoice(null, 'format')
    setPreviewLockedByUser(false)
    setDirection('none')
    setStep('format')
  }

  const calcCols = (emRatio: number, fontSizePx = 13) =>
    Math.max(12, Math.floor(widthMeasurePx() / (fontSizePx * emRatio)))

  const sizeLabel = createMemo(() => formatFileSize(plan().prebuilt.sizeBytes))

  const languageLabel = (cjk: UnifiedFontConfig['selection']['cjk']) => {
    if (cjk === 'cn') return t('choose.summaryCjkCn')
    if (cjk === 'tc') return t('choose.summaryCjkTc')
    if (cjk === 'jp') return t('choose.summaryCjkJp')
    if (cjk === 'kr') return t('choose.summaryCjkKr')
    return t('choose.latinOnly')
  }

  const iconsLabel = (nf: UnifiedFontConfig['selection']['nerdFont']) => {
    if (nf === 'none') return t('choose.noIcons')
    if (nf === 'default') return t('choose.summaryNfDefault')
    return nf === 'mono' ? 'NF Mono' : 'NF Propo'
  }

  const receiptProps = createMemo(() => ({
    config: config(),
    familyName: exactFamily(),
    previewFontFamily: previewFontFamily(),
    featureSettings: featureSettings(),
    styleLabel:
      config().selection.style === 'normal' ? t('choose.normalStyle') : t('choose.defaultStyle'),
    widthLabel:
      config().selection.width === 'default'
        ? t('specimen.widthDefault')
        : config().selection.width === 'narrow'
          ? t('specimen.widthNarrow')
          : t('specimen.widthSlim'),
    widthUnits: WIDTH_ITEMS.find((item) => item.id === config().selection.width)?.units ?? 600,
    ligatureLabel: config().selection.ligature
      ? t('choose.summaryLigatureOn')
      : t('choose.summaryLigatureOff'),
    languageLabel: languageLabel(config().selection.cjk),
    iconsLabel: iconsLabel(config().selection.nerdFont),
    formatLabel: formatLabel(config().build.format, config().build.hinted),
    sizeLabel: sizeLabel(),
    releaseTag: plan().prebuilt.releaseTag,
    downloadable: downloadable(),
  }))

  const stepLabel = (id: ChooseStepId) => {
    switch (id) {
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
    <section class="flex h-full min-h-0 w-full flex-col overflow-hidden px-5 pt-4 pb-0 sm:px-6 lg:(px-8 py-4) xl:px-10">
      <Stepper.Root
        value={step()}
        onValueChange={(value) => {
          const next = String(value) as ChooseStepId
          if (STEPS.includes(next)) {
            goToStep(next)
          }
        }}
        class="flex min-h-0 w-full flex-1 flex-col gap-4 lg:gap-6"
      >
        {/* Stepper bar */}
        <div class="flex shrink-0 items-center justify-between gap-2 border-b border-border pb-3 lg:gap-4">
          <div class="flex min-w-0 flex-1 items-center gap-2 lg:gap-3">
            <a href={buildDownloadPath(locale())} aria-label={t('choose.backToOverview')} title={t('choose.backToOverview')} class="inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border bg-surface px-2 font-mono text-xs text-muted transition-colors hover:(border-border-strong text-ink) sm:px-2.5">
              <span class="i-lucide-arrow-left text-xs" />
              <span class="hidden sm:inline">{t('choose.backToOverview')}</span>
            </a>
            <span aria-hidden="true" class="hidden h-4 w-px shrink-0 bg-border sm:block" />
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
                      <Stepper.Indicator class="flex size-5 shrink-0 items-center justify-center rounded-full border border-border-strong bg-bg font-mono text-xs font-medium leading-none tabular-nums text-muted transition-colors duration-200 group-data-[active]:(border-ink bg-ink text-bg) group-data-[status=completed]:(border-accent-alt/50 bg-accent-alt-soft text-accent-alt)">
                        {idx() < stepIndex() ? (
                          <span class="i-lucide-check text-xs" />
                        ) : (
                          idx() + 1
                        )}
                      </Stepper.Indicator>
                      <Stepper.Title class="hidden whitespace-nowrap group-data-[active]:inline lg:inline">
                        {stepLabel(id)}
                      </Stepper.Title>
                    </Stepper.Trigger>
                    <Show when={idx() < STEPS.length - 1}>
                      <Stepper.Separator class="h-[1px] w-1.5 shrink-0 bg-border transition-colors duration-250 data-[status=completed]:bg-accent-alt/50 sm:w-2.5 lg:(mx-0.5 w-3.5)" />
                    </Show>
                  </Stepper.Item>
                )}
              </For>
            </Stepper.List>
          </div>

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
          class="-mx-5 min-h-0 flex-1 overflow-y-auto px-5 pb-5 sm:(-mx-6 px-6) lg:(mx-0 grid grid-cols-[minmax(0,1.08fr)_minmax(0,0.92fr)] items-stretch gap-6 overflow-hidden px-0 pb-0) xl:gap-8"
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
                    onFontSizeChange={handlePreviewFontSizeChange}
                    fontWeight={previewWeight()}
                    onFontWeightChange={handlePreviewWeightChange}
                    compareDefault={compareDefault()}
                    onCompareDefaultChange={setCompareDefault}
                    archiveName={plan().prebuilt.archiveName}
                    channel={plan().prebuilt.channel}
                    releaseTag={plan().prebuilt.releaseTag}
                    sizeLabel={sizeLabel()}
                    formatLabel={formatLabel(config().build.format, config().build.hinted)}
                    githubUrl={plan().prebuilt.githubUrl}
                    downloadable={downloadable()}
                    showInlineDownload={downloadable() && step() !== 'get'}
                    inDialog
                  />
                </div>
              </DialogContent>
            </DialogRoot>
          </div>

          {/* Left: conversational step panel */}
          <div class="flex min-w-0 flex-col lg:(min-h-0 px-4) xl:px-8">
            <div class={['-ml-5 flex min-h-0 flex-1 flex-col pl-5 lg:overflow-y-auto', step() === 'get' ? 'lg:pr-0' : 'lg:pr-2']}><div ref={setStepBodyEl} class="my-auto flow-root w-full py-2">
            {/* Step 1: Format (vertically stacked options) */}
            <Stepper.Content value="format" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-5">
                <h2 class="section-title mt-0 pl-[21px]">{t('choose.formatQuestion')}</h2>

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
                        opt.fmt === 'otf' || opt.fmt === 'woff2'
                          ? false
                          : opt.fmt === 'ttf' && opt.hinted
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
                            'flex w-full items-center justify-between gap-4 rounded-md border px-5 py-3.5 text-left transition-colors',
                            disabled()
                              ? 'cursor-not-allowed border-dashed border-border bg-surface/45 opacity-55'
                              : active()
                                ? 'cursor-pointer border-accent-alt bg-accent-alt-soft'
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
                          <RadioCheck active={active()} />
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
                <h2 class="section-title mt-0 pl-[21px]">{t('choose.styleQuestion')}</h2>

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
                                ? 'border-accent-alt bg-accent-alt-soft'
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
                              <RadioCheck active={active()} />
                            </div>
                            <div
                              class="-mx-3 space-y-1 rounded-sm bg-bg/80 p-3 font-mono text-lg leading-snug text-ink"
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
                            ? 'bg-accent-alt-soft font-semibold text-accent-alt'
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
                <div class="flex flex-wrap items-center justify-between gap-2 px-[21px]">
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
                            'flex w-full cursor-pointer flex-col gap-2.5 rounded-md border p-5 text-left transition-colors',
                            active()
                              ? 'border-accent-alt bg-accent-alt-soft'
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
                              <RadioCheck active={active()} />
                            </div>
                          </div>
                          <div
                            class="-mx-3 overflow-hidden whitespace-nowrap rounded-sm bg-bg/80 px-3 py-2 font-mono text-sm leading-relaxed text-ink"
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
                <h2 class="section-title mt-0 pl-[21px]">{t('choose.langQuestion')}</h2>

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
                            'flex cursor-pointer flex-col gap-2 rounded-md border px-5 py-4 text-left transition-colors',
                            active()
                              ? 'border-accent-alt bg-accent-alt-soft'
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
                <div class="flex flex-wrap items-center justify-between gap-2 px-[21px]">
                  <h2 class="section-title mt-0">{t('choose.iconsQuestion')}</h2>
                  <Show when={config().selection.cjk !== 'none' && config().selection.nerdFont !== 'none'}>
                    <span class="rounded-full bg-accent-alt-soft px-2.5 py-0.5 font-mono text-xs font-medium text-accent-alt">
                      {t('choose.cjkIncludesNfNote')}
                    </span>
                  </Show>
                </div>

                <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                  <div class="relative">
                    <button
                      type="button"
                      aria-pressed={config().selection.nerdFont === 'none' ? 'true' : 'false'}
                      onClick={() => updateSelection({ nerdFont: 'none' })}
                      class={[
                        'flex h-full w-full cursor-pointer flex-col gap-3 rounded-md border p-5 text-left transition-colors',
                        config().selection.nerdFont === 'none'
                          ? 'border-accent-alt bg-accent-alt-soft'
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
                      <div class="-mx-3 overflow-x-auto whitespace-nowrap rounded-sm bg-bg/80 px-3 py-2.5 font-mono text-xs text-ink">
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
                        ? 'border-accent-alt bg-accent-alt-soft'
                        : 'border-border bg-surface hover:border-border-strong',
                    ]}
                  >
                    <span class="font-mono text-base font-bold text-ink">
                      {t('choose.iconsOnTitle')}
                    </span>
                    <div
                      class="-mx-3 overflow-x-auto whitespace-nowrap rounded-sm bg-bg/80 px-3 py-2.5 font-mono text-xs text-ink"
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
                  <div class="flex flex-col gap-2.5">
                    <div class="flex items-center justify-between gap-3 px-4">
                      <span class="font-mono text-xs font-medium text-muted">
                        {t('choose.iconsVariantTitle')}
                      </span>
                      <button
                        type="button"
                        aria-expanded={nfDetailsOpen() ? 'true' : 'false'}
                        onClick={() => setNfDetailsOpen((v) => !v)}
                        class="inline-flex shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-full border border-border bg-surface px-2.5 py-1 font-mono text-xs text-muted transition-colors hover:(border-border-strong text-ink) sm:(gap-1.5 px-3 py-1.5)"
                      >
                        <span>{nfDetailsOpen() ? t('icons.detailsHide') : t('icons.detailsToggle')}</span>
                        <span
                          class={['i-lucide-chevron-down text-sm transition-transform', { 'rotate-180': nfDetailsOpen() }]}
                        />
                      </button>
                    </div>
                    <div class="flex flex-col gap-2.5">
                      <For each={NF_VARIANT_ROWS}>
                        {(row) => {
                          const disabled = () =>
                            !isNerdFontAllowed(
                              row.id,
                              config().selection.cjk,
                              config().selection.width,
                            )
                          const desc = () => {
                            if (row.id === 'default') {
                              return nfDetailsOpen() ? t('icons.nfDefaultDesc') : t('icons.nfDefaultShort')
                            }
                            if (row.id === 'mono') {
                              return nfDetailsOpen() ? t('icons.nfMonoDesc') : t('icons.nfMonoShort')
                            }
                            return nfDetailsOpen() ? t('icons.nfPropoDesc') : t('icons.nfPropoShort')
                          }
                          const selected = () => config().selection.nerdFont === row.id
                          const variantBtn = (
                            <button
                              type="button"
                              disabled={disabled()}
                              aria-pressed={selected() ? 'true' : 'false'}
                              onClick={() => {
                                if (!disabled()) updateSelection({ nerdFont: row.id })
                              }}
                              class={[
                                'w-full space-y-4 rounded-md border p-4 text-left transition-colors',
                                disabled()
                                  ? 'cursor-not-allowed border-dashed border-border bg-surface/45 opacity-55'
                                  : selected()
                                    ? 'cursor-pointer border-accent-alt bg-accent-alt-soft'
                                    : 'cursor-pointer border-border bg-surface hover:border-border-strong',
                              ]}
                            >
                              <NfVariantSpecimen row={row} desc={desc()} />
                              <Show when={nfDetailsOpen()}>
                                <NfVariantDetails row={row} />
                              </Show>
                            </button>
                          )
                          return (
                            <Show when={disabled()} fallback={variantBtn}>
                              <Tooltip>
                                <div class="relative block w-full">
                                  {variantBtn}
                                  <TooltipTrigger
                                    type="button"
                                    aria-label={t('choose.compactWidthNoNfVariantNote')}
                                    class="absolute inset-0 cursor-help rounded-md bg-transparent"
                                  />
                                </div>
                                <TooltipContent>{t('choose.compactWidthNoNfVariantNote')}</TooltipContent>
                              </Tooltip>
                            </Show>
                          )
                        }}
                      </For>
                    </div>
                  </div>
                </Show>
              </div>
            </Stepper.Content>

            {/* Step 6: Get It */}
            <Stepper.Content value="get" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-7 pb-4 sm:space-y-8">
                <SponsorCard />

                {/* Summary card (consistent across all breakpoints; full receipt shown right on desktop, below on mobile) */}
                <div class="specimen-card space-y-4 p-5 sm:p-6">
                  <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div class="min-w-0 space-y-1.5">
                      <div class="flex flex-wrap items-center gap-2">
                        <h2 class="m-0 font-mono text-[clamp(1.3rem,2.4vw,1.7rem)] font-bold tracking-tight text-ink">
                          {exactFamily()}
                        </h2>
                        <span
                          class={[
                            'rounded-full border px-2 py-0.5 font-mono text-xs font-semibold uppercase',
                            plan().prebuilt.channel === 'beta'
                              ? 'border-border-strong bg-surface-elevated text-muted'
                              : 'border-accent-alt/35 bg-accent-alt-soft text-accent-alt',
                          ]}
                        >
                          {plan().prebuilt.channel === 'beta' ? t('choose.beta') : t('choose.stable')}
                        </span>
                      </div>
                      <Show when={downloadable()}>
                        <p class="m-0 break-all font-mono text-xs text-subtle">
                          {plan().prebuilt.archiveName}
                        </p>
                      </Show>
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

                  <Show when={!downloadable()}>
                    <div class="rounded-md border border-accent/40 bg-accent/7 px-3.5 py-2.5 font-mono text-xs text-ink">
                      {t('choose.noPrebuiltMatchNote')}
                    </div>
                  </Show>

                  <Show when={downloadable() && plan().remainingFeatures.length > 0}>
                    <div class="flex flex-wrap items-center justify-between gap-2.5 rounded-md border border-accent/35 bg-accent/7 px-3.5 py-2.5 font-mono text-xs text-ink">
                      <span>{t('choose.extraFeaturesNote').replace('{list}', plan().remainingFeatures.join(', '))}</span>
                      <a
                        href={playgroundHref()}
                        class="inline-flex shrink-0 items-center gap-1 font-semibold text-accent-ink underline decoration-accent/50 underline-offset-4 hover:decoration-accent"
                      >
                        <span>{t('choose.openInPlayground')}</span>
                        <span class="i-lucide-arrow-right text-xs" />
                      </a>
                    </div>
                  </Show>
                </div>

                {/* Mobile/tablet receipt card (desktop renders it in the right column) */}
                <div class="lg:hidden">
                  <ChooseReceiptCard {...receiptProps()} />
                </div>
              </div>
            </Stepper.Content>

            </div></div>
            {/* Desktop step navigator */}
            <div class="mt-4 hidden shrink-0 items-center justify-between gap-3 border-t border-border pt-4 lg:flex">
              <StepNavigator
                step={step()}
                prevLabel={t('choose.prevBtn')}
                skipLabel={t('choose.skipToGet')}
                nextLabel={t('choose.nextBtn')}
                onSkipToGet={() => goToStep('get')}
              />
            </div>
          </div>

          {/* Right: full-height live preview on steps 1–5; specimen receipt card on step 6 */}
          <div class="hidden lg:flex lg:min-h-0 lg:flex-col">
            <Show
              when={step() !== 'get'}
              fallback={<ChooseReceiptCard {...receiptProps()} />}
            >
              <ChooseLivePreview
                mode={previewMode()}
                onSelectMode={handleSelectPreviewMode}
                config={config()}
                previewFontFamily={previewFontFamily()}
                featureSettings={featureSettings()}
                fontSizePx={previewFontSize()}
                onFontSizeChange={handlePreviewFontSizeChange}
                fontWeight={previewWeight()}
                onFontWeightChange={handlePreviewWeightChange}
                compareDefault={compareDefault()}
                onCompareDefaultChange={setCompareDefault}
                archiveName={plan().prebuilt.archiveName}
                channel={plan().prebuilt.channel}
                releaseTag={plan().prebuilt.releaseTag}
                sizeLabel={sizeLabel()}
                formatLabel={formatLabel(config().build.format, config().build.hinted)}
                githubUrl={plan().prebuilt.githubUrl}
                downloadable={downloadable()}
                showInlineDownload={downloadable()}
              />
            </Show>
          </div>
        </div>

        {/* Mobile fixed bottom navigator (outside scroll body) */}
        <div class="-mx-5 flex shrink-0 items-center justify-between gap-3 border-t border-border bg-bg/95 px-5 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur-md sm:(-mx-6 px-6) lg:hidden">
          <StepNavigator
            step={step()}
            prevLabel={t('choose.prevBtn')}
            skipLabel={t('choose.skipToGet')}
            nextLabel={t('choose.nextBtn')}
            onSkipToGet={() => goToStep('get')}
          />
        </div>
        </div>
      </Stepper.Root>
    </section>
  )
}
