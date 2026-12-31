import { Menu } from 'brace-ui/menu'
import type { JSX } from '@solidjs/web'
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js'

import type { CjkLocale, FontWidth } from '../data/features'
import { useI18n } from '../i18n'
import type { AcquisitionPlan } from '../lib/acquisition'
import {
  buildArtifactSummary,
  resolveExportPrimaryAction,
} from '../lib/artifact-summary'
import type { UnifiedFontConfig } from '../lib/font-config'
import {
  DEFAULT_WEIGHT_MAPPING,
  type FontBuildArtifact,
  type FontBuildErrorKind,
  type FontBuildOptions,
  type FontBuildProgress,
} from '../lib/font-processor'
import {
  type ExportFontFormat,
  formatFileSize,
  getFormatDisabledReasonKey,
  getNerdFontDisabledReasonKey,
  isFormatAllowed,
  isHintedAllowed,
  isNerdFontAllowed,
  type NerdFontVariant,
  type ResolvedReleaseArchive,
} from '../lib/release-matrix'
import { MIRROR_PRESETS } from '../lib/font-downloader'
import { supportsWasmPatcher } from '../lib/wasm-font-processor'
import { ArtifactSummary } from './ArtifactSummary'
import {
  PillTab,
  PillTabsList,
  Select,
  type SelectOption,
  Slider,
  TabsRoot,
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from './ui'

const WEIGHT_ITEMS = [
  { key: 'thin', label: 'Thin' },
  { key: 'extralight', label: 'ExtraLight' },
  { key: 'light', label: 'Light' },
  { key: 'regular', label: 'Regular' },
  { key: 'medium', label: 'Medium' },
  { key: 'semibold', label: 'SemiBold' },
  { key: 'bold', label: 'Bold' },
  { key: 'extrabold', label: 'ExtraBold' },
] as const

export type ExportDialogTab = 'download' | 'config' | 'cli'

export interface ExportDialogError {
  kind: FontBuildErrorKind
  technicalDetails: string
}

export interface ExportDialogContentProps {
  initialTab?: ExportDialogTab
  width: FontWidth
  format: ExportFontFormat
  onFormatChange: (value: ExportFontFormat) => void
  cjk: CjkLocale
  onCjkChange: (value: CjkLocale) => void
  nerdFont: NerdFontVariant
  onNerdFontChange: (value: NerdFontVariant) => void
  hinted: boolean
  setHinted: (value: boolean) => void
  familyName: string
  setFamilyName: (value: string) => void
  fontLineHeight: number
  setFontLineHeight: (value: number) => void
  standardZero: boolean
  setStandardZero: (value: boolean) => void
  legacyThinWeight: boolean
  setLegacyThinWeight: (value: boolean) => void
  weightMapping: Record<string, number>
  onWeightChange: (key: string, value: number) => void
  onResetWeights: () => void
  releaseTag: string
  setReleaseTag: (value: string) => void
  customMirror: string
  setCustomMirror: (value: string) => void
  localFile: File | null
  setLocalFile: (file: File | null) => void
  isCached: boolean
  resolvedArchive: ResolvedReleaseArchive
  unifiedConfig: UnifiedFontConfig
  acquisitionPlan: AcquisitionPlan
  buildOptions: FontBuildOptions
  configJson: string
  cliCommand: string
  copiedKey: string | null
  onCopy: (key: string, text: string) => void
  building: boolean
  progress: FontBuildProgress | null
  buildError: ExportDialogError | null
  warnings: readonly string[]
  lastArtifact: FontBuildArtifact | null
  onBuild: () => void
  onRedownload: () => void
  onCancel: () => void
}

function TooltipLines(props: { text: string }): JSX.Element {
  const match = /^(.*?)([（(].*[）)])$/.exec(props.text.trim())
  if (!match) {
    return <>{props.text}</>
  }
  return (
    <span class="flex flex-col gap-0.5 text-center">
      <span class="block">{match[1]?.trim()}</span>
      <span class="block opacity-75">{match[2]}</span>
    </span>
  )
}

export function ExportDialogContent(props: ExportDialogContentProps): JSX.Element {
  const { t } = useI18n()
  const [activeTab, setActiveTab] = createSignal<ExportDialogTab>(() => props.initialTab ?? 'download')
  const [advancedOpen, setAdvancedOpen] = createSignal(false)
  const [errorDetailOpen, setErrorDetailOpen] = createSignal(false)
  const [dragActive, setDragActive] = createSignal(false)
  const [wasmSupported, setWasmSupported] = createSignal(true)
  let fileInputRef: HTMLInputElement | undefined

  onSettled(() => {
    if (typeof window !== 'undefined') {
      setWasmSupported(supportsWasmPatcher())
    }
  })

  const hasCustomWeights = createMemo(() =>
    WEIGHT_ITEMS.some(({ key }) => props.weightMapping[key] !== DEFAULT_WEIGHT_MAPPING[key]),
  )

  const summary = createMemo(() =>
    buildArtifactSummary(props.unifiedConfig, props.acquisitionPlan, {
      standardZero: props.standardZero,
      legacyThinWeight: props.legacyThinWeight,
      hasCustomWeightMapping: hasCustomWeights(),
      localFile: props.localFile ? { name: props.localFile.name, size: props.localFile.size } : null,
      isCached: props.isCached,
    }),
  )

  const actionState = createMemo(() =>
    resolveExportPrimaryAction({
      mode: props.acquisitionPlan.mode,
      hasLocalFile: Boolean(props.localFile),
      hasOverrides: props.acquisitionPlan.hasMetricOrNameOverride,
      hasExtraFeatures: props.acquisitionPlan.remainingFeatures.length > 0,
      building: props.building,
      hasError: Boolean(props.buildError),
      hasArtifact: Boolean(props.lastArtifact),
    }),
  )

  const buildStageIndex = createMemo(() => {
    const p = props.progress
    if (!p) return -1
    if (p.stage === 'checking' || p.stage === 'idle') return 0
    if (p.stage === 'downloading') return 1
    if (p.stage === 'loading' || p.stage === 'patching') return 2
    if (p.stage === 'packaging') return 3
    if (p.stage === 'done') return 4
    return -1
  })

  const progressCaption = createMemo(() => {
    const p = props.progress
    if (!p) return ''
    if (p.stage === 'checking') return t('playground.stageChecking')
    if (p.stage === 'downloading') {
      const base = p.fromCache
        ? t('playground.stageDownloadingCached')
        : t('playground.stageDownloading')
      const bytes =
        p.loadedBytes !== undefined
          ? p.totalBytes
            ? `${formatFileSize(p.loadedBytes) ?? ''} / ${formatFileSize(p.totalBytes) ?? ''}`
            : (formatFileSize(p.loadedBytes) ?? '')
          : ''
      const mirror =
        !p.fromCache && p.mirrorLabel && p.mirrorIndex && p.mirrorCount
          ? t('playground.stageMirror')
              .replace('{host}', p.mirrorLabel)
              .replace('{i}', String(p.mirrorIndex))
              .replace('{n}', String(p.mirrorCount))
          : ''
      return [base, bytes, mirror].filter(Boolean).join(' · ')
    }
    if (p.stage === 'loading') return t('playground.stageLoading')
    if (p.stage === 'patching') {
      if (p.fileIndex && p.fileCount) {
        return t('playground.stagePatching')
          .replace('{i}', String(p.fileIndex))
          .replace('{n}', String(p.fileCount))
      }
      return t('playground.stagePatch')
    }
    if (p.stage === 'packaging') return t('playground.stagePackaging')
    if (p.stage === 'done' && props.lastArtifact) {
      return t('playground.doneSummary')
        .replace('{file}', props.lastArtifact.filename)
        .replace('{n}', String(props.lastArtifact.patchedFiles))
    }
    return ''
  })

  const errorTitle = createMemo(() => {
    const err = props.buildError
    if (!err) return ''
    if (err.kind === 'invalid-zip') return t('playground.errInvalidZipTitle')
    if (err.kind === 'invalid-file') return t('playground.errInvalidFileTitle')
    if (err.kind === 'package') return t('playground.errPackageTitle')
    if (err.kind === 'patch') return t('playground.errPatchTitle')
    return t('playground.errNetworkTitle')
  })

  const errorHint = createMemo(() => {
    const err = props.buildError
    if (!err) return ''
    if (err.kind === 'invalid-zip' || err.kind === 'invalid-file') {
      return t('playground.errHintLocalFile')
    }
    return t('playground.errHintPreserved')
  })

  const cjkOptions = createMemo<readonly SelectOption<CjkLocale>[]>(() => [
    { value: 'none', label: t('playground.optLatinOnly') },
    { value: 'cn', label: t('playground.optCjkCn') },
    { value: 'tc', label: t('playground.optCjkTc') },
    { value: 'jp', label: t('playground.optCjkJp') },
    { value: 'kr', label: t('playground.optCjkKr') },
  ])

  const formatOptions = createMemo<readonly SelectOption<ExportFontFormat>[]>(() => {
    const { cjk, nerdFont, width } = props
    return [
      { value: 'variable', label: t('playground.optVariable'), disabled: !isFormatAllowed('variable', cjk, nerdFont, width) },
      { value: 'ttf', label: t('playground.optTtf'), disabled: !isFormatAllowed('ttf', cjk, nerdFont, width) },
      { value: 'otf', label: 'OTF', disabled: !isFormatAllowed('otf', cjk, nerdFont, width) },
      { value: 'woff2', label: 'WOFF2', disabled: !isFormatAllowed('woff2', cjk, nerdFont, width) },
    ]
  })

  const nerdFontOptions = createMemo<readonly SelectOption<NerdFontVariant>[]>(() => {
    const { cjk, width } = props
    return [
      { value: 'default', label: t('playground.optNfDefault'), disabled: !isNerdFontAllowed('default', cjk, width) },
      { value: 'mono', label: 'NFMono', disabled: !isNerdFontAllowed('mono', cjk, width) },
      { value: 'propo', label: 'NFPropo', disabled: !isNerdFontAllowed('propo', cjk, width) },
      { value: 'none', label: t('playground.optNone') },
    ]
  })

  const formatConstraintHint = createMemo(() => {
    const varReason = getFormatDisabledReasonKey('variable', props.cjk, props.nerdFont, props.width)
    if (varReason && props.format === 'ttf') {
      return t(`choose.${varReason}`)
    }
    const nfReason = getNerdFontDisabledReasonKey('mono', props.cjk, props.width)
    if (nfReason && props.cjk === 'none' && props.nerdFont === 'default') {
      return t(`choose.${nfReason}`)
    }
    return null
  })

  const canToggleHinted = createMemo(() =>
    isHintedAllowed(props.cjk, props.nerdFont, props.format, props.width),
  )

  const acceptLocalFile = (fileList: FileList | null | undefined) => {
    const file = fileList?.[0]
    if (file) {
      props.setLocalFile(file)
    }
  }

  const pickFileButton = (label: string, tall = false) => (
    <button
      type="button"
      onClick={() => fileInputRef?.click()}
      onDragOver={(e) => {
        e.preventDefault()
        setDragActive(true)
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragActive(false)
        acceptLocalFile(e.dataTransfer?.files)
      }}
      class={[
        'flex w-full cursor-pointer items-center justify-center rounded-sm border border-dashed px-3 text-center font-mono text-xs transition-colors',
        tall ? 'min-h-20 flex-col gap-1.5 py-5' : 'gap-2 py-2.5',
        dragActive()
          ? 'border-accent bg-accent-soft text-ink'
          : props.localFile
            ? 'border-border-strong bg-accent-soft text-ink hover:border-ink/40'
            : 'border-border-strong bg-bg/50 text-muted hover:(border-ink/40 text-ink)',
      ]}
    >
      <span class={['i-lucide-upload shrink-0', tall ? 'text-base' : 'text-xs']} />
      <span class={tall ? 'max-w-full leading-relaxed' : 'max-w-full truncate'}>{label}</span>
    </button>
  )

  const switchToTab = (tab: ExportDialogTab) => {
    setActiveTab(tab)
  }

  return (
    <div class="flex w-full flex-col gap-3">
      <input
        ref={fileInputRef}
        type="file"
        accept=".zip,.ttf,.otf,.woff2"
        class="hidden"
        onChange={(e) => {
          acceptLocalFile(e.currentTarget.files)
          e.currentTarget.value = ''
        }}
      />

      {/* Compact 3-tab bar centered vertically with close button */}
      <div class="flex h-8 items-center pr-10">
        <TabsRoot
          value={activeTab()}
          onValueChange={(value) => switchToTab(value as ExportDialogTab)}
        >
          <PillTabsList>
            <PillTab value="download">{t('playground.buildShortBtn')}</PillTab>
            <PillTab value="config">{t('playground.tabConfig')}</PillTab>
            <PillTab value="cli">{t('playground.tabCli')}</PillTab>
          </PillTabsList>
        </TabsRoot>
      </div>

      <Show when={activeTab() === 'download'}>
        <div class="export-panel-max-h flex flex-col gap-3 overflow-y-auto">
          {/* Always-visible compact final artifact summary */}
          <ArtifactSummary summary={summary()} fontLineHeight={props.fontLineHeight} />

          {/* Core 3 selectors */}
          <div class="flex flex-col gap-2">
            <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Select
                label={t('playground.format')}
                labelClass="px-3"
                value={props.format}
                options={formatOptions()}
                onChange={props.onFormatChange}
              />
              <Select
                label={t('playground.cjk')}
                labelClass="px-3"
                value={props.cjk}
                options={cjkOptions()}
                onChange={props.onCjkChange}
              />
              <Select
                label={t('playground.nerdFont')}
                labelClass="px-3"
                value={props.nerdFont}
                options={nerdFontOptions()}
                onChange={props.onNerdFontChange}
              />
            </div>
            <Show when={formatConstraintHint()}>
              {(hint) => (
                <p class="m-0 font-mono text-xs text-subtle">
                  {hint()}
                </p>
              )}
            </Show>
          </div>

          {/* Collapsible advanced settings panel (toggled from header bar) */}
          <Show when={advancedOpen()}>
            <div class="flex flex-col gap-3 border-t border-border pt-3">
              <div class="grid grid-cols-1 gap-3 border-b border-border pb-3 sm:grid-cols-2 sm:gap-5">
                  {/* Left: Build source (tall dropzone + custom mirror) */}
                  <div class="flex flex-col gap-2.5">
                    <div class="flex items-center justify-between gap-2 px-3">
                      <p class="m-0 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
                        {t('playground.advancedSourceSection')}
                      </p>
                      <Show when={props.localFile}>
                        <button
                          type="button"
                          onClick={() => props.setLocalFile(null)}
                          class="inline-flex cursor-pointer items-center gap-1 font-mono text-xs text-accent-ink hover:underline"
                        >
                          <span class="i-lucide-x text-xs" />
                          <span>{t('playground.localFileClear')}</span>
                        </button>
                      </Show>
                    </div>

                    <div class="flex flex-1 flex-col">
                      {pickFileButton(props.localFile ? props.localFile.name : t('playground.localFileHint'), true)}
                    </div>

                    <div class="flex flex-col gap-1">
                      <div class="flex items-center px-3">
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            class="inline-flex cursor-help items-center gap-1 font-mono text-xs text-subtle hover:text-ink"
                          >
                            <span>{t('playground.customMirror')}</span>
                            <span class="i-lucide-help-circle text-xs" />
                          </TooltipTrigger>
                          <TooltipContent>
                            {t('playground.customMirrorHint')}
                          </TooltipContent>
                        </Tooltip>
                      </div>
                      <div class="relative flex items-center">
                        <input
                          type="text"
                          value={props.customMirror}
                          onInput={(e) => props.setCustomMirror(e.currentTarget.value)}
                          placeholder={t('playground.customMirrorPlaceholder')}
                          class="h-8 w-full rounded-sm border border-border-strong bg-surface-elevated pl-3 pr-9 font-mono text-xs text-ink outline-none focus:border-accent"
                        />
                        <Menu.Root>
                          <Menu.Trigger
                            aria-label={t('playground.customMirror')}
                            class="group absolute right-0.5 flex size-7 cursor-pointer items-center justify-center rounded-sm text-muted outline-none transition-colors hover:(bg-surface text-ink) focus-visible:(ring-2 ring-accent) data-[popup-open]:(bg-surface text-ink)"
                          >
                            <span class="i-lucide-chevron-down text-xs transition-transform duration-150 group-data-[popup-open]:rotate-180" />
                          </Menu.Trigger>
                          <Menu.Portal>
                            <Menu.Positioner side="bottom" align="end" sideOffset={6} class="z-[60] outline-none">
                              <Menu.Popup class="min-w-44 origin-top rounded-md border border-border-strong bg-surface-elevated p-1 text-ink shadow-pop outline-none [transition-property:opacity,transform] duration-160 ease-out data-[side=top]:origin-bottom data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5">
                                <For each={MIRROR_PRESETS}>
                                  {(preset) => {
                                    const active = () => props.customMirror.trim() === preset.template
                                    return (
                                      <Menu.Item
                                        onClick={() => props.setCustomMirror(active() ? '' : preset.template)}
                                        class={[
                                          'flex cursor-pointer items-center justify-between gap-3 rounded-sm px-2.5 py-1.5 font-mono text-xs outline-none select-none transition-colors data-[highlighted]:(bg-surface text-ink)',
                                          active() ? 'font-medium text-ink' : 'text-muted',
                                        ]}
                                      >
                                        <span class="truncate">{preset.label}</span>
                                        <Show when={active()}>
                                          <span class="i-lucide-check shrink-0 text-xs text-accent-alt" />
                                        </Show>
                                      </Menu.Item>
                                    )
                                  }}
                                </For>
                              </Menu.Popup>
                            </Menu.Positioner>
                          </Menu.Portal>
                        </Menu.Root>
                      </div>
                    </div>
                  </div>

                  {/* Right: Family name, font line-height, and compact toggle cards */}
                  <div class="flex flex-col justify-between gap-3">
                    <label class="flex flex-col gap-1">
                      <span class="block px-3 font-mono text-xs text-muted">
                        {t('playground.familyName')}
                      </span>
                      <input
                        type="text"
                        value={props.familyName}
                        onInput={(e) => props.setFamilyName(e.currentTarget.value)}
                        placeholder="Maple Mono"
                        class="h-9 w-full rounded-sm border border-border-strong bg-surface-elevated px-3 font-mono text-xs text-ink outline-none focus:(border-accent ring-2 ring-accent-soft)"
                      />
                    </label>

                    <div class="flex flex-col gap-1">
                      <div class="flex items-center justify-between px-3">
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            class="inline-flex cursor-help items-center gap-1 font-mono text-xs text-muted hover:text-ink"
                          >
                            <span>{t('playground.fontLineHeight')}</span>
                            <span class="i-lucide-help-circle text-xs" />
                          </TooltipTrigger>
                          <TooltipContent><TooltipLines text={t('playground.fontLineHeightHint')} /></TooltipContent>
                        </Tooltip>
                        <span class="font-mono text-xs font-semibold tabular-nums text-ink">
                          {props.fontLineHeight.toFixed(2)}×
                        </span>
                      </div>
                      <div class="flex h-7 items-center">
                        <Slider
                          min={0.8}
                          max={1.6}
                          step={0.05}
                          value={props.fontLineHeight}
                          onValueChange={props.setFontLineHeight}
                          ariaLabel={t('playground.fontLineHeight')}
                          class="w-full"
                        />
                      </div>
                    </div>

                    <div class="flex flex-wrap items-center gap-2 sm:flex-nowrap">
                      <Show when={canToggleHinted()}>
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            aria-pressed={props.hinted ? 'true' : 'false'}
                            onClick={() => props.setHinted(!props.hinted)}
                            class={[
                              'flex flex-1 cursor-pointer items-center justify-between gap-1.5 whitespace-nowrap rounded-sm border px-3 py-2 font-mono text-xs transition-colors',
                              props.hinted
                                ? 'border-accent-alt/60 bg-accent-alt-soft text-ink'
                                : 'border-border bg-surface/60 text-muted hover:(border-border-strong text-ink)',
                            ]}
                          >
                            <span>Hinting</span>
                            <span
                              aria-hidden="true"
                              class={[
                                'flex size-3.5 shrink-0 items-center justify-center rounded-full border',
                                props.hinted
                                  ? 'border-accent-alt bg-accent-alt text-cta-ink'
                                  : 'border-border-strong',
                              ]}
                            >
                              <Show when={props.hinted}>
                                <span class="i-lucide-check text-[9px]" />
                              </Show>
                            </span>
                          </TooltipTrigger>
                          <TooltipContent><TooltipLines text={t('playground.hinted')} /></TooltipContent>
                        </Tooltip>
                      </Show>

                      <Tooltip>
                        <TooltipTrigger
                          type="button"
                          aria-pressed={props.standardZero ? 'true' : 'false'}
                          onClick={() => props.setStandardZero(!props.standardZero)}
                          class={[
                            'flex flex-1 cursor-pointer items-center justify-between gap-1.5 whitespace-nowrap rounded-sm border px-3 py-2 font-mono text-xs transition-colors',
                            props.standardZero
                              ? 'border-accent-alt/60 bg-accent-alt-soft text-ink'
                              : 'border-border bg-surface/60 text-muted hover:(border-border-strong text-ink)',
                          ]}
                        >
                          <span>{t('playground.overrideStandardZero')}</span>
                          <span
                            aria-hidden="true"
                            class={[
                              'flex size-3.5 shrink-0 items-center justify-center rounded-full border',
                              props.standardZero
                                ? 'border-accent-alt bg-accent-alt text-cta-ink'
                                : 'border-border-strong',
                            ]}
                          >
                            <Show when={props.standardZero}>
                              <span class="i-lucide-check text-[9px]" />
                            </Show>
                          </span>
                        </TooltipTrigger>
                        <TooltipContent><TooltipLines text={t('playground.standardZero')} /></TooltipContent>
                      </Tooltip>

                      <Tooltip>
                        <TooltipTrigger
                          type="button"
                          aria-pressed={props.legacyThinWeight ? 'true' : 'false'}
                          onClick={() => props.setLegacyThinWeight(!props.legacyThinWeight)}
                          class={[
                            'flex flex-1 cursor-pointer items-center justify-between gap-1.5 whitespace-nowrap rounded-sm border px-3 py-2 font-mono text-xs transition-colors',
                            props.legacyThinWeight
                              ? 'border-accent-alt/60 bg-accent-alt-soft text-ink'
                              : 'border-border bg-surface/60 text-muted hover:(border-border-strong text-ink)',
                          ]}
                        >
                          <span>{t('playground.overrideLegacyWeight')}</span>
                          <span
                            aria-hidden="true"
                            class={[
                              'flex size-3.5 shrink-0 items-center justify-center rounded-full border',
                              props.legacyThinWeight
                                ? 'border-accent-alt bg-accent-alt text-cta-ink'
                                : 'border-border-strong',
                            ]}
                          >
                            <Show when={props.legacyThinWeight}>
                              <span class="i-lucide-check text-[9px]" />
                            </Show>
                          </span>
                        </TooltipTrigger>
                        <TooltipContent><TooltipLines text={t('playground.legacyThinWeight')} /></TooltipContent>
                      </Tooltip>
                    </div>
                  </div>
                </div>

                {/* Interactive slider grid for custom weight mapping */}
                <div class="flex flex-col gap-2">
                  <div class="flex items-center justify-between px-3">
                    <span class="font-mono text-xs text-muted">{t('playground.weightMapping')}</span>
                    <button
                      type="button"
                      disabled={!hasCustomWeights()}
                      onClick={props.onResetWeights}
                      class={[
                        'inline-flex h-7 items-center gap-1 rounded-full px-2 font-mono text-xs transition-colors',
                        hasCustomWeights()
                          ? 'cursor-pointer text-muted hover:(bg-surface text-ink)'
                          : 'cursor-not-allowed text-subtle opacity-40',
                      ]}
                    >
                      <span class="i-lucide-rotate-ccw text-xs" />
                      <span>{t('playground.resetWeights')}</span>
                    </button>
                  </div>
                  <div class="grid grid-cols-1 gap-x-5 gap-y-2 px-3 sm:grid-cols-2">
                    <For each={WEIGHT_ITEMS}>
                      {(item) => {
                        const val = () => props.weightMapping[item.key] ?? DEFAULT_WEIGHT_MAPPING[item.key] ?? 400
                        const modified = () => val() !== DEFAULT_WEIGHT_MAPPING[item.key]
                        return (
                          <div class="flex items-center gap-2.5">
                            <span class="w-20 shrink-0 font-mono text-xs text-muted">
                              {item.label}
                            </span>
                            <Slider
                              min={100}
                              max={900}
                              step={10}
                              value={val()}
                              onValueChange={(next) => props.onWeightChange(item.key, next)}
                              ariaLabel={item.label}
                              class="min-w-0 flex-1"
                            />
                            <span
                              class={[
                                'w-8 shrink-0 text-right font-mono text-xs font-semibold tabular-nums',
                                modified() ? 'text-accent-alt' : 'text-ink',
                              ]}
                            >
                              {val()}
                            </span>
                          </div>
                        )
                      }}
                    </For>
                  </div>
                </div>
              </div>
          </Show>

          {/* Progress / Done / Failure feedback */}
          <Show when={!props.buildError ? props.progress : null}>
            {(prog) => (
              <div class="flex flex-col gap-2 rounded-md bg-surface p-3">
                <ol class="m-0 grid list-none grid-cols-5 gap-1 p-0 font-mono text-xs">
                  <For
                    each={[
                      t('playground.stageCheck'),
                      t('playground.stageFetch'),
                      t('playground.stagePatch'),
                      t('playground.stagePack'),
                      t('playground.stageDone'),
                    ]}
                  >
                    {(label, idx) => {
                      const active = () => buildStageIndex() === idx()
                      const done = () => buildStageIndex() > idx() || prog().stage === 'done'
                      return (
                        <li
                          class={[
                            'truncate rounded-xs px-1 py-0.5 text-center leading-tight',
                            done()
                              ? 'bg-accent-alt-soft font-medium text-accent-alt'
                              : active()
                                ? 'bg-accent-soft font-semibold text-accent-ink'
                                : 'text-subtle opacity-60',
                          ]}
                        >
                          {label}
                        </li>
                      )
                    }}
                  </For>
                </ol>

                <Show when={prog().stage !== 'done'}>
                  <div class="h-1.5 w-full overflow-hidden rounded-full bg-border">
                    <div
                      class={[
                        'h-full rounded-full bg-accent transition-[width] duration-150',
                        prog().percent === null ? 'w-1/3 animate-pulse' : '',
                      ]}
                      style={prog().percent !== null ? { width: `${prog().percent}%` } : undefined}
                    />
                  </div>
                </Show>

                <Show when={progressCaption()}>
                  <p class={['m-0 font-mono text-xs', prog().stage === 'done' ? 'font-medium text-accent-alt' : 'text-muted']}>
                    {progressCaption()}
                  </p>
                </Show>
              </div>
            )}
          </Show>

          <Show when={props.buildError}>
            {(err) => (
              <div class="flex flex-col gap-2.5 rounded-md border border-danger/35 bg-danger-soft p-3.5">
                <div class="flex flex-col gap-0.5">
                  <p class="m-0 font-mono text-xs font-semibold text-danger-ink">
                    {errorTitle()}
                  </p>
                  <p class="m-0 font-mono text-xs text-muted">
                    {errorHint()}
                  </p>
                </div>

                {pickFileButton(t('playground.localFileHint'))}

                <button
                  type="button"
                  onClick={() => setErrorDetailOpen((v) => !v)}
                  class="inline-flex cursor-pointer items-center gap-1 font-mono text-xs text-subtle hover:text-ink"
                >
                  <span class={['i-lucide-chevron-right text-xs transition-transform', { 'rotate-90': errorDetailOpen() }]} />
                  <span>{t('playground.errorDetailsToggle')}</span>
                </button>
                <Show when={errorDetailOpen()}>
                  <pre class="m-0 max-h-28 overflow-auto rounded-xs bg-bg/80 p-2 font-mono text-xs text-danger-ink">
                    <code>{err().technicalDetails}</code>
                  </pre>
                </Show>
              </div>
            )}
          </Show>

          <Show when={props.warnings.length > 0}>
            <div class="rounded-sm border border-warning/35 bg-warning-soft px-3 py-2">
              <p class="m-0 font-mono text-xs font-semibold text-warning-ink">
                {t('playground.warningsTitle')}
              </p>
              <ul class="m-0 mt-1 flex list-disc flex-col gap-0.5 pl-4 font-mono text-xs text-muted">
                <For each={props.warnings}>{(w) => <li>{w}</li>}</For>
              </ul>
            </div>
          </Show>

          <Show when={!wasmSupported() && actionState().primary === 'build'}>
            <div
              role="alert"
              class="flex items-start gap-2 rounded-md border border-accent-line bg-accent-soft px-3 py-2 font-mono text-xs text-ink"
            >
              <span class="i-lucide-triangle-alert mt-0.5 shrink-0 text-sm text-accent-ink" />
              <span>{t('playground.wasmUnsupported')}</span>
            </div>
          </Show>

          {/* Footer bar: Advanced toggle left + single primary CTA right */}
          <div class="flex flex-wrap items-center justify-between gap-2 pt-3">
            <button
              type="button"
              aria-expanded={advancedOpen() ? 'true' : 'false'}
              onClick={() => setAdvancedOpen((v) => !v)}
              class={[
                'inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-3 font-mono text-xs transition-colors',
                advancedOpen()
                  ? 'bg-surface font-medium text-ink'
                  : 'text-muted hover:(bg-surface text-ink)',
              ]}
            >
              <span class="i-lucide-sliders-horizontal text-xs" />
              <span>{t('playground.advancedOptions')}</span>
              <span
                class={['i-lucide-chevron-down text-xs transition-transform', { 'rotate-180': advancedOpen() }]}
              />
            </button>

            <div class="flex flex-wrap items-center justify-end gap-2">
            <Show when={actionState().showReplaceFile}>
              <button
                type="button"
                onClick={() => fileInputRef?.click()}
                class="pill-secondary h-9 cursor-pointer px-3.5 text-xs"
              >
                {t('playground.replaceFileBtn')}
              </button>
            </Show>

            <Show when={actionState().showManualDownload}>
              <a
                href={props.resolvedArchive.githubUrl}
                target="_blank"
                rel="noreferrer"
                class="pill-secondary h-9 px-3.5 text-xs"
              >
                <span>{t('playground.processorCta')}</span>
                <span class="i-lucide-arrow-up-right text-xs" />
              </a>
            </Show>

            <Show when={actionState().primary === 'building'}>
              <button
                type="button"
                onClick={props.onCancel}
                class="pill-secondary h-9 cursor-pointer px-4 text-xs"
              >
                {t('playground.cancelBtn')}
              </button>
            </Show>

            <Show when={actionState().primary === 'exact-download'}>
              <a
                href={props.acquisitionPlan.prebuilt.githubUrl}
                target="_blank"
                rel="noreferrer"
                class="pill-primary h-9 px-5 text-xs"
              >
                <span class="i-lucide-download text-sm" />
                <span>{t('playground.downloadDirectBtn')}</span>
              </a>
            </Show>

            <Show when={actionState().primary === 'build'}>
              <button
                type="button"
                disabled={!wasmSupported()}
                onClick={props.onBuild}
                class="pill-primary h-9 cursor-pointer px-5 text-xs disabled:(cursor-not-allowed opacity-60)"
              >
                <span class="i-lucide-hammer text-sm" />
                <span>{t('playground.buildBtn')}</span>
              </button>
            </Show>

            <Show when={actionState().primary === 'retry'}>
              <button
                type="button"
                disabled={!wasmSupported()}
                onClick={props.onBuild}
                class="pill-primary h-9 cursor-pointer px-5 text-xs disabled:(cursor-not-allowed opacity-60)"
              >
                <span class="i-lucide-rotate-ccw text-sm" />
                <span>{t('playground.retryBtn')}</span>
              </button>
            </Show>

            <Show when={actionState().primary === 'redownload'}>
              <button
                type="button"
                onClick={props.onRedownload}
                class="pill-primary h-9 cursor-pointer px-5 text-xs"
              >
                <span class="i-lucide-download text-sm" />
                <span>{t('playground.redownloadBtn')}</span>
              </button>
            </Show>

            <Show when={actionState().primary === 'cli'}>
              <button
                type="button"
                onClick={() => switchToTab('cli')}
                class="pill-primary h-9 cursor-pointer px-5 text-xs"
              >
                <span class="i-lucide-terminal text-sm" />
                <span>{t('playground.openCliTab')}</span>
              </button>
            </Show>
            </div>
          </div>
        </div>
      </Show>

      <Show when={activeTab() === 'config'}>
        <div class="relative rounded-md bg-surface p-4">
          <button
            type="button"
            onClick={() => props.onCopy('config', props.configJson)}
            class="absolute top-3 right-3 inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-sm bg-surface-elevated px-2.5 font-mono text-xs text-muted shadow-sm transition-colors hover:text-ink"
          >
            <span
              class={
                props.copiedKey === 'config'
                  ? 'i-lucide-check text-xs text-accent-alt'
                  : 'i-lucide-copy text-xs'
              }
            />
            <span>
              {props.copiedKey === 'config' ? t('playground.copiedBtn') : t('playground.copyBtn')}
            </span>
          </button>
          <pre class="m-0 max-h-80 overflow-auto pr-20 font-mono text-xs leading-relaxed text-ink">
            <code>{props.configJson}</code>
          </pre>
        </div>
      </Show>

      <Show when={activeTab() === 'cli'}>
        <div class="relative rounded-md bg-surface p-4">
          <button
            type="button"
            onClick={() => props.onCopy('cli', props.cliCommand)}
            class="absolute top-3 right-3 inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-sm bg-surface-elevated px-2.5 font-mono text-xs text-muted shadow-sm transition-colors hover:text-ink"
          >
            <span
              class={
                props.copiedKey === 'cli'
                  ? 'i-lucide-check text-xs text-accent-alt'
                  : 'i-lucide-copy text-xs'
              }
            />
            <span>
              {props.copiedKey === 'cli' ? t('playground.copiedBtn') : t('playground.copyBtn')}
            </span>
          </button>
          <pre class="m-0 overflow-x-auto pr-20 font-mono text-xs leading-relaxed text-ink">
            <code>{props.cliCommand}</code>
          </pre>
        </div>
      </Show>
    </div>
  )
}
