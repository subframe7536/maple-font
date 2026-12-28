import type { JSX } from '@solidjs/web'
import { createMemo, createSignal, For, onSettled, Show } from 'solid-js'

import type { CjkLocale, FontWidth } from '../data/features'
import { useI18n } from '../i18n'
import type { AcquisitionPlan } from '../lib/acquisition'
import type { UnifiedFontConfig } from '../lib/font-config'
import {
  DEFAULT_WEIGHT_MAPPING,
  type FontBuildOptions,
  type FontBuildProgress,
} from '../lib/font-processor'
import {
  type ExportFontFormat,
  formatFileSize,
  isFormatAllowed,
  isHintedAllowed,
  isNerdFontAllowed,
  type NerdFontVariant,
  type ResolvedReleaseArchive,
} from '../lib/release-matrix'
import { supportsWasmPatcher } from '../lib/wasm-font-processor'
import { AppConfigCard } from './AppConfigCard'
import {
  PillTab,
  PillTabsList,
  Select,
  type SelectOption,
  Slider,
  Switch,
  TabsPanel,
  TabsRoot,
} from './ui'

const WEIGHT_KEYS = [
  'thin',
  'extralight',
  'light',
  'regular',
  'medium',
  'semibold',
  'bold',
  'extrabold',
] as const

const CJK_OPTIONS: readonly SelectOption<CjkLocale>[] = [
  { value: 'none', label: 'None' },
  { value: 'cn', label: 'CN (SC)' },
  { value: 'tc', label: 'TC' },
  { value: 'jp', label: 'JP' },
  { value: 'kr', label: 'KR' },
]

export interface ExportDialogContentProps {
  width: () => FontWidth
  format: () => ExportFontFormat
  onFormatChange: (value: ExportFontFormat) => void
  cjk: () => CjkLocale
  onCjkChange: (value: CjkLocale) => void
  nerdFont: () => NerdFontVariant
  onNerdFontChange: (value: NerdFontVariant) => void
  hinted: () => boolean
  setHinted: (value: boolean) => void
  familyName: () => string
  setFamilyName: (value: string) => void
  fontLineHeight: () => number
  setFontLineHeight: (value: number) => void
  standardZero: () => boolean
  setStandardZero: (value: boolean) => void
  legacyThinWeight: () => boolean
  setLegacyThinWeight: (value: boolean) => void
  weightMapping: () => Record<string, number>
  onWeightChange: (key: string, value: number) => void
  onResetWeights: () => void
  releaseTag: () => string
  setReleaseTag: (value: string) => void
  customMirror: () => string
  setCustomMirror: (value: string) => void
  localFile: () => File | null
  setLocalFile: (file: File | null) => void
  resolvedArchive: () => ResolvedReleaseArchive
  unifiedConfig: () => UnifiedFontConfig
  acquisitionPlan: () => AcquisitionPlan
  buildOptions: () => FontBuildOptions
  configJson: () => string
  cliCommand: () => string
  copiedKey: () => string | null
  onCopy: (key: string, text: string) => void
  building: () => boolean
  progress: () => FontBuildProgress | null
  buildError: () => string | null
  warnings: () => readonly string[]
  doneSummary: () => string | null
  onBuild: () => void
  onCancel: () => void
}

export function ExportDialogContent(props: ExportDialogContentProps): JSX.Element {
  const { t } = useI18n()
  const [activeTab, setActiveTab] = createSignal('processor')
  const [advancedOpen, setAdvancedOpen] = createSignal(false)
  const [errorDetailOpen, setErrorDetailOpen] = createSignal(false)
  const [dragActive, setDragActive] = createSignal(false)
  const [wasmSupported, setWasmSupported] = createSignal(true)
  let fileInputRef: HTMLInputElement | undefined

  const buildStageIndex = createMemo(() => {
    const p = props.progress()
    if (!p) return -1
    if (p.stage === 'idle') return 0
    if (p.stage === 'downloading') return 1
    if (p.stage === 'loading' || p.stage === 'patching') return 2
    if (p.stage === 'packaging') return 3
    if (p.stage === 'done') return 4
    return -1
  })

  const prebuiltSize = createMemo(() => formatFileSize(props.acquisitionPlan().prebuilt.sizeBytes))

  onSettled(() => {
    if (typeof window !== 'undefined') {
      setWasmSupported(supportsWasmPatcher())
    }
  })

  const formatOptions = createMemo<readonly SelectOption<ExportFontFormat>[]>(() => {
    const cjk = props.cjk()
    const nf = props.nerdFont()
    const width = props.width()
    return [
      { value: 'variable', label: 'Variable (VF)', disabled: !isFormatAllowed('variable', cjk, nf, width) },
      { value: 'ttf', label: 'TTF', disabled: !isFormatAllowed('ttf', cjk, nf, width) },
      { value: 'otf', label: 'OTF', disabled: !isFormatAllowed('otf', cjk, nf, width) },
      { value: 'woff2', label: 'WOFF2', disabled: !isFormatAllowed('woff2', cjk, nf, width) },
    ]
  })

  const nerdFontOptions = createMemo<readonly SelectOption<NerdFontVariant>[]>(() => {
    const cjk = props.cjk()
    const width = props.width()
    return [
      { value: 'default', label: 'NF (Default)', disabled: !isNerdFontAllowed('default', cjk, width) },
      { value: 'mono', label: 'NFMono', disabled: !isNerdFontAllowed('mono', cjk, width) },
      { value: 'propo', label: 'NFPropo', disabled: !isNerdFontAllowed('propo', cjk, width) },
      { value: 'none', label: 'None' },
    ]
  })

  const canToggleHinted = createMemo(() =>
    isHintedAllowed(props.cjk(), props.nerdFont(), props.format(), props.width()),
  )

  const acceptLocalFile = (fileList: FileList | null | undefined) => {
    const file = fileList?.[0]
    if (file) {
      props.setLocalFile(file)
    }
  }

  return (
    <TabsRoot value={activeTab()} onValueChange={setActiveTab} class="w-full space-y-4">
      <div class="overflow-x-auto pb-0.5">
        <PillTabsList>
          <PillTab value="processor">{t('playground.tabProcessor')}</PillTab>
          <PillTab value="apps">{t('choose.tabApps')}</PillTab>
          <PillTab value="config">{t('playground.tabConfig')}</PillTab>
          <PillTab value="cli">{t('playground.tabCli')}</PillTab>
        </PillTabsList>
      </div>

      <TabsPanel value="processor" class="export-panel-max-h space-y-4 overflow-y-auto pr-1 [[hidden]]:hidden">
        {/* Acquisition-mode recommendation banner */}
        <Show when={props.acquisitionPlan().mode === 'prebuilt'}>
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--sage)]/45 bg-[var(--sage-soft)]/55 px-4 py-3">
            <div class="min-w-0 space-y-0.5">
              <div class="flex items-center gap-2">
                <p class="m-0 font-mono text-[12px] font-semibold text-[var(--ink)]">
                  {t('playground.prebuiltMatchTitle')}
                </p>
                <Show when={props.acquisitionPlan().prebuilt.channel === 'beta'}>
                  <span class="rounded-full bg-[var(--accent-soft)] px-1.5 py-0.5 font-mono text-[9.5px] font-semibold uppercase text-[var(--accent)]">
                    {t('choose.beta')}
                  </span>
                </Show>
              </div>
              <p class="m-0 truncate font-mono text-[11px] tabular-nums text-[var(--muted)]">
                {props.acquisitionPlan().prebuilt.archiveName} · {props.acquisitionPlan().prebuilt.releaseTag}
                {prebuiltSize() ? ` · ${prebuiltSize()}` : ''}
              </p>
            </div>
            <a
              href={props.acquisitionPlan().prebuilt.githubUrl}
              target="_blank"
              rel="noreferrer"
              class="pill-primary h-8.5 shrink-0 px-3.5 text-[11.5px]"
            >
              <span class="i-lucide-download text-[13px]" />
              <span>{t('choose.downloadZip')}</span>
            </a>
          </div>
        </Show>

        <Show when={props.acquisitionPlan().mode === 'app-config'}>
          <div class="space-y-2.5 rounded-md border border-[var(--accent)]/40 bg-[var(--accent-soft)]/45 px-4 py-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div class="min-w-0 space-y-0.5">
                <p class="m-0 font-mono text-[12px] font-semibold text-[var(--ink)]">
                  {t('playground.appConfigMatchTitle')}
                </p>
                <p class="m-0 truncate font-mono text-[11px] tabular-nums text-[var(--muted)]">
                  {props.acquisitionPlan().prebuilt.archiveName} · {props.acquisitionPlan().prebuilt.releaseTag}
                  {prebuiltSize() ? ` · ${prebuiltSize()}` : ''}
                </p>
              </div>
              <div class="flex shrink-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab('apps')}
                  class="pill-secondary h-8 cursor-pointer px-3 text-[11px]"
                >
                  <span>{t('playground.openAppConfig')}</span>
                </button>
                <a
                  href={props.acquisitionPlan().prebuilt.githubUrl}
                  target="_blank"
                  rel="noreferrer"
                  class="pill-primary h-8 px-3 text-[11px]"
                >
                  <span class="i-lucide-download text-[12.5px]" />
                  <span>{t('choose.downloadZip')}</span>
                </a>
              </div>
            </div>
            <p class="m-0 font-mono text-[11px] leading-[1.55] text-[var(--muted)]">
              {t('playground.appConfigMatchHint').replace('{list}', props.acquisitionPlan().remainingFeatures.join(', '))}
            </p>
          </div>
        </Show>

        <Show when={props.acquisitionPlan().mode === 'cli-build'}>
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-4 py-3">
            <div class="min-w-0 space-y-0.5">
              <p class="m-0 font-mono text-[12px] font-semibold text-[var(--ink)]">
                {t('playground.cliMatchTitle')}
              </p>
              <p class="m-0 font-mono text-[11px] leading-[1.55] text-[var(--muted)]">
                {t('playground.cliMatchHint')}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('cli')}
              class="pill-primary h-8 shrink-0 cursor-pointer px-3.5 text-[11.5px]"
            >
              <span class="i-lucide-terminal text-[13px]" />
              <span>{t('playground.openCliTab')}</span>
            </button>
          </div>
        </Show>

        {/* Release archive selectors */}
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Select
            label={t('playground.format')}
            value={props.format()}
            options={formatOptions()}
            onChange={props.onFormatChange}
          />
          <Select
            label={t('playground.cjk')}
            value={props.cjk()}
            options={CJK_OPTIONS}
            onChange={props.onCjkChange}
          />
          <Select
            label={t('playground.nerdFont')}
            value={props.nerdFont()}
            options={nerdFontOptions()}
            onChange={props.onNerdFontChange}
          />
        </div>

        {/* Naming + font-embedded line height */}
        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label class="space-y-1.5">
            <span class="block font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--subtle)]">
              {t('playground.familyName')}
            </span>
            <input
              type="text"
              value={props.familyName()}
              onInput={(e) => props.setFamilyName(e.currentTarget.value)}
              placeholder="Maple Mono"
              class="h-9 w-full rounded-sm border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-3 font-mono text-[12.5px] text-[var(--ink)] outline-none transition-colors focus:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)])"
            />
          </label>

          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <span class="font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--subtle)]">
                {t('playground.fontLineHeight')}
              </span>
              <span class="font-mono text-[11.5px] font-semibold tabular-nums text-[var(--ink)]">
                {props.fontLineHeight().toFixed(2)}×
              </span>
            </div>
            <div class="flex h-9 items-center">
              <Slider
                min={0.8}
                max={1.6}
                step={0.05}
                value={props.fontLineHeight()}
                onValueChange={props.setFontLineHeight}
                ariaLabel={t('playground.fontLineHeight')}
                class="w-full"
              />
            </div>
            <p class="m-0 font-mono text-[10px] text-[var(--subtle)]">
              {t('playground.fontLineHeightHint')}
            </p>
          </div>
        </div>

        <Show when={canToggleHinted() || props.localFile()}>
          <div class="flex flex-wrap items-center justify-between gap-3">
            <Show when={canToggleHinted()}>
              <label class="flex shrink-0 cursor-pointer items-center gap-2">
                <span class="font-mono text-[11.5px] text-[var(--muted)]">
                  {t('playground.hinted')}
                </span>
                <Switch checked={props.hinted()} onCheckedChange={props.setHinted} />
              </label>
            </Show>
            <Show when={props.localFile()}>
              {(file) => (
                <div class="flex items-center gap-2 font-mono text-[11px] text-[var(--ink)]">
                  <span class="truncate">{file().name}</span>
                  <button
                    type="button"
                    onClick={() => props.setLocalFile(null)}
                    class="cursor-pointer text-[var(--accent)] hover:underline"
                  >
                    {t('playground.localFileClear')}
                  </button>
                </div>
              )}
            </Show>
          </div>
        </Show>

        {/* Collapsible advanced patching & base-archive options */}
        <div class="rounded-md border border-[var(--border)] bg-[var(--bg)]/40">
          <button
            type="button"
            aria-expanded={advancedOpen() ? 'true' : 'false'}
            onClick={() => setAdvancedOpen((v) => !v)}
            class="flex w-full cursor-pointer items-center justify-between px-3.5 py-2.5 font-mono text-[11.5px] font-medium text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
          >
            <span>{t('playground.advancedOptions')}</span>
            <span
              class={`i-lucide-chevron-down text-[14px] transition-transform ${advancedOpen() ? 'rotate-180' : ''}`}
            />
          </button>
          <Show when={advancedOpen()}>
            <div class="space-y-3 border-t border-[var(--border)] px-3.5 py-3">
              {/* Internal base archive & offline local file */}
              <div class="space-y-2 rounded-sm border border-[var(--border)] bg-[var(--surface)]/65 p-3">
                <div class="flex items-center justify-between gap-2">
                  <span class="font-mono text-[10.5px] uppercase tracking-[0.06em] text-[var(--subtle)]">
                    {t('playground.baseArchive')}
                  </span>
                  <span class="truncate font-mono text-[11.5px] font-medium text-[var(--ink)]">
                    {props.localFile() ? props.localFile()!.name : props.resolvedArchive().archiveName}
                  </span>
                </div>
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
                  class={`flex w-full cursor-pointer items-center justify-center gap-2 rounded-sm border border-dashed px-3 py-2 text-center font-mono text-[11px] transition-colors ${
                    dragActive() || props.localFile()
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--ink)]'
                      : 'border-[var(--border-strong)] bg-[var(--bg)]/50 text-[var(--muted)] hover:(border-[var(--ink)]/40 text-[var(--ink)])'
                  }`}
                >
                  <span class="i-lucide-upload shrink-0 text-[12.5px]" />
                  <span class="truncate">
                    {props.localFile() ? props.localFile()!.name : t('playground.localFileHint')}
                  </span>
                </button>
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
              </div>
              <label class="flex cursor-pointer items-center justify-between gap-3">
                <span class="font-mono text-[11.5px] text-[var(--ink)]">
                  {t('playground.standardZero')}
                </span>
                <Switch checked={props.standardZero()} onCheckedChange={props.setStandardZero} />
              </label>

              <label class="flex cursor-pointer items-center justify-between gap-3">
                <span class="font-mono text-[11.5px] text-[var(--ink)]">
                  {t('playground.legacyThinWeight')}
                </span>
                <Switch
                  checked={props.legacyThinWeight()}
                  onCheckedChange={props.setLegacyThinWeight}
                />
              </label>

              <div class="space-y-1.5">
                <div class="flex items-center justify-between">
                  <span class="font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--subtle)]">
                    {t('playground.weightMapping')}
                  </span>
                  <button
                    type="button"
                    onClick={props.onResetWeights}
                    class="cursor-pointer font-mono text-[10.5px] text-[var(--muted)] hover:text-[var(--ink)]"
                  >
                    {t('playground.resetWeights')}
                  </button>
                </div>
                <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <For each={WEIGHT_KEYS}>
                    {(key) => (
                      <label class="space-y-0.5">
                        <span class="block font-mono text-[10px] capitalize text-[var(--subtle)]">
                          {key}
                        </span>
                        <input
                          type="number"
                          min={100}
                          max={900}
                          step={10}
                          value={props.weightMapping()[key] ?? DEFAULT_WEIGHT_MAPPING[key]}
                          onInput={(e) => {
                            const num = Number(e.currentTarget.value)
                            if (Number.isFinite(num)) {
                              props.onWeightChange(key, num)
                            }
                          }}
                          class="h-8 w-full rounded-sm border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-2 font-mono text-[11.5px] tabular-nums text-[var(--ink)] outline-none focus:border-[var(--accent)]"
                        />
                      </label>
                    )}
                  </For>
                </div>
              </div>

              <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <label class="space-y-1">
                  <span class="block font-mono text-[10.5px] text-[var(--subtle)]">
                    {t('playground.releaseTag')}
                  </span>
                  <input
                    type="text"
                    value={props.releaseTag()}
                    onInput={(e) => props.setReleaseTag(e.currentTarget.value)}
                    class="h-8 w-full rounded-sm border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-2 font-mono text-[11.5px] text-[var(--ink)] outline-none focus:border-[var(--accent)]"
                  />
                </label>
                <label class="space-y-1 sm:col-span-2">
                  <span class="block font-mono text-[10.5px] text-[var(--subtle)]">
                    {t('playground.customMirror')}
                  </span>
                  <input
                    type="text"
                    value={props.customMirror()}
                    onInput={(e) => props.setCustomMirror(e.currentTarget.value)}
                    placeholder={t('playground.customMirrorPlaceholder')}
                    class="h-8 w-full rounded-sm border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-2 font-mono text-[11.5px] text-[var(--ink)] outline-none focus:border-[var(--accent)]"
                  />
                </label>
              </div>
            </div>
          </Show>
        </div>

        {/* Status / 5-step progress / error recovery / warnings (only shown when active) */}
        <Show
          when={
            props.progress() ||
            props.doneSummary() ||
            props.buildError() ||
            props.warnings().length > 0
          }
        >
        <div class="space-y-3 rounded-md bg-[var(--surface)] p-3.5">

          <Show when={props.progress()}>
            {(prog) => (
              <div class="space-y-2.5">
                {/* 5 real workflow stages — no fake percentage guessing */}
                <ol class="m-0 grid grid-cols-5 gap-1 p-0 list-none font-mono text-[9.5px]">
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
                          class={`rounded-sm border px-1.5 py-1 text-center leading-tight ${
                            done()
                              ? 'border-[var(--sage)]/50 bg-[var(--sage-soft)] text-[var(--sage)]'
                              : active()
                                ? 'border-[var(--accent)]/60 bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                                : 'border-[var(--border)] bg-[var(--bg)]/50 text-[var(--subtle)]'
                          }`}
                        >
                          {label}
                        </li>
                      )
                    }}
                  </For>
                </ol>
                <p class="m-0 font-mono text-[11px] text-[var(--muted)]">{prog().message}</p>
              </div>
            )}
          </Show>

          <Show when={props.doneSummary()}>
            {(msg) => (
              <p class="m-0 font-mono text-[11.5px] font-medium text-[var(--sage)]">{msg()}</p>
            )}
          </Show>

          <Show when={props.buildError()}>
            {(msg) => (
              <div class="space-y-2 rounded-md border border-red-500/35 bg-red-500/10 p-3">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <p class="m-0 font-mono text-[11.5px] font-semibold text-red-600 dark:text-red-400">
                    {t('playground.buildFailedTitle')}
                  </p>
                  <button
                    type="button"
                    onClick={props.onBuild}
                    class="cursor-pointer rounded-full border border-red-500/40 bg-[var(--bg)] px-2.5 py-0.5 font-mono text-[10.5px] text-[var(--ink)] hover:border-red-500"
                  >
                    {t('playground.retryBtn')}
                  </button>
                </div>
                <p class="m-0 font-mono text-[11px] text-[var(--muted)]">
                  {t('playground.buildFailedHint')}
                </p>
                <button
                  type="button"
                  onClick={() => setErrorDetailOpen((v) => !v)}
                  class="cursor-pointer font-mono text-[10.5px] text-[var(--subtle)] underline underline-offset-2"
                >
                  {t('playground.errorDetailsToggle')}
                </button>
                <Show when={errorDetailOpen()}>
                  <pre class="m-0 max-h-28 overflow-auto rounded-xs bg-[var(--bg)]/80 p-2 font-mono text-[10.5px] text-red-600 dark:text-red-400">
                    <code>{msg()}</code>
                  </pre>
                </Show>
              </div>
            )}
          </Show>

          <Show when={props.warnings().length > 0}>
            <div class="rounded-sm border border-amber-500/35 bg-amber-500/10 p-2.5">
              <p class="m-0 font-mono text-[11px] font-semibold text-amber-600 dark:text-amber-400">
                {t('playground.warningsTitle')}
              </p>
              <ul class="m-0 mt-1 list-disc space-y-0.5 pl-4 font-mono text-[10.5px] text-[var(--muted)]">
                <For each={props.warnings()}>{(w) => <li>{w}</li>}</For>
              </ul>
            </div>
          </Show>
        </div>
        </Show>

        {/* Browser compatibility notice for optimized WASM build */}
        <Show when={!wasmSupported()}>
          <div
            role="alert"
            class="flex items-start gap-2 rounded-md border border-[var(--accent-line)] bg-[var(--accent-soft)] px-3 py-2.5 font-mono text-[11.5px] leading-[1.55] text-[var(--ink)]"
          >
            <span class="i-lucide-triangle-alert mt-0.5 shrink-0 text-[13px] text-[var(--accent)]" />
            <span>{t('playground.wasmUnsupported')}</span>
          </div>
        </Show>

        {/* Actions */}
        <Show when={props.acquisitionPlan().mode !== 'cli-build'}>
        <div class="flex flex-wrap items-center justify-between gap-3 pt-0.5">
          <a
            href={props.resolvedArchive().githubUrl}
            target="_blank"
            rel="noreferrer"
            class="inline-flex items-center gap-1.5 font-mono text-[12px] text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
          >
            <span>{t('playground.processorCta')}</span>
            <span class="i-lucide-arrow-up-right text-[13px]" />
          </a>

          <div class="flex items-center gap-2">
            <Show when={props.building()}>
              <button
                type="button"
                onClick={props.onCancel}
                class="pill-secondary h-9 cursor-pointer px-3.5 text-[12px]"
              >
                <span>{t('playground.cancelBtn')}</span>
              </button>
            </Show>
            <button
              type="button"
              disabled={props.building() || !wasmSupported()}
              onClick={props.onBuild}
              class={[
                props.acquisitionPlan().mode === 'browser-build' ? 'pill-primary' : 'pill-secondary',
                'h-9 cursor-pointer px-4 text-[12px] disabled:(cursor-not-allowed opacity-60)',
              ]}
            >
              <span
                class={
                  props.building()
                    ? 'i-lucide-loader-circle animate-spin text-[13px]'
                    : 'i-lucide-download text-[13px]'
                }
              />
              <span>{props.building() ? t('playground.buildingBtn') : t('playground.buildBtn')}</span>
            </button>
          </div>
        </div>
        </Show>
      </TabsPanel>

      <TabsPanel value="apps" class="export-panel-max-h overflow-y-auto pr-1 [[hidden]]:hidden">
        <AppConfigCard config={props.unifiedConfig} />
      </TabsPanel>

      <TabsPanel value="config" class="[[hidden]]:hidden">
        <div class="relative rounded-md bg-[var(--surface)] p-4">
          <button
            type="button"
            onClick={() => props.onCopy('config', props.configJson())}
            class="absolute top-3 right-3 inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-sm bg-[var(--surface-elevated)] px-2.5 font-mono text-[11px] text-[var(--muted)] shadow-sm transition-colors hover:text-[var(--ink)]"
          >
            <span
              class={
                props.copiedKey() === 'config'
                  ? 'i-lucide-check text-[12px] text-[var(--sage)]'
                  : 'i-lucide-copy text-[12px]'
              }
            />
            <span>
              {props.copiedKey() === 'config' ? t('playground.copiedBtn') : t('playground.copyBtn')}
            </span>
          </button>
          <pre class="m-0 max-h-80 overflow-auto pr-20 font-mono text-[12px] leading-[1.65] text-[var(--ink)]">
            <code>{props.configJson()}</code>
          </pre>
        </div>
      </TabsPanel>

      <TabsPanel value="cli" class="[[hidden]]:hidden">
        <div class="relative rounded-md bg-[var(--surface)] p-4">
          <button
            type="button"
            onClick={() => props.onCopy('cli', props.cliCommand())}
            class="absolute top-3 right-3 inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-sm bg-[var(--surface-elevated)] px-2.5 font-mono text-[11px] text-[var(--muted)] shadow-sm transition-colors hover:text-[var(--ink)]"
          >
            <span
              class={
                props.copiedKey() === 'cli'
                  ? 'i-lucide-check text-[12px] text-[var(--sage)]'
                  : 'i-lucide-copy text-[12px]'
              }
            />
            <span>
              {props.copiedKey() === 'cli' ? t('playground.copiedBtn') : t('playground.copyBtn')}
            </span>
          </button>
          <pre class="m-0 overflow-x-auto pr-20 font-mono text-[12px] leading-[1.65] text-[var(--ink)]">
            <code>{props.cliCommand()}</code>
          </pre>
        </div>
      </TabsPanel>
    </TabsRoot>
  )
}
