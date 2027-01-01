import { useLocation, useNavigate } from '@solidjs/router'
import { Resizable } from 'brace-ui/resizable'
import type { JSX } from '@solidjs/web'
import { Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import {
  type CjkLocale,
  type FontWidth,
  NORMAL_PRESET_FEATURES,
  type OpenTypeFeatureDef,
  toFontFeatureSettings,
} from '../data/features'
import {
  loadPlaygroundMarkdown,
  PLAYGROUND_TEXT_PRESETS,
  type PlaygroundTextPresetId,
} from '../data/playground'
import { useI18n } from '../i18n'
import { resolveAcquisitionPlan } from '../lib/acquisition'
import { createCopyFeedback } from '../lib/clipboard'
import {
  buildEffectiveFeatureSet,
  DIALOG_QUERY_KEY,
  fontConfigQuery,
  parseFontConfigFromParams,
  serializeFontConfigToParams,
  type UnifiedFontConfig,
} from '../lib/font-config'
import { DEFAULT_CORS_MIRRORS, hasCachedArchive } from '../lib/font-downloader'
import {
  type CustomTagRule,
  DEFAULT_WEIGHT_MAPPING,
  type FontBuildArtifact,
  FontBuildError,
  type FontBuildOptions,
  type FontBuildProgress,
  type FontProcessor,
  toBuildCliCommand,
  toBuildConfigJson,
} from '../lib/font-processor'
import {
  DEFAULT_RELEASE_TAG,
  type ExportFontFormat,
  type NerdFontVariant,
  resolveEffectiveSelectionWithPreference,
  resolveReleaseArchive,
  type SelectionPreference,
} from '../lib/release-matrix'
import { createWasmFontProcessor, triggerArtifactDownload } from '../lib/wasm-font-processor'
import {
  ExportDialogContent,
  type ExportDialogError,
  type ExportDialogTab,
} from './ExportDialogContent'
import { type FeatureFilter, FeaturesPanelContent } from './playground/FeaturesPanel'
import { PlaygroundEditorCard } from './playground/PlaygroundEditorCard'
import { TypographyControlsContent } from './playground/TypographyControls'
import {
  DialogContent,
  DialogRoot,
  DialogTrigger,
} from './ui'

interface PlaygroundViewProps {
  processor?: FontProcessor
}

const PLAYGROUND_DEFAULT_CONFIG: UnifiedFontConfig = {
  selection: {
    style: 'default',
    width: 'default',
    cjk: 'none',
    nerdFont: 'default',
    ligature: true,
  },
  extraFeatures: [],
  preview: {
    weight: 400,
    fontSize: 16,
    lineHeight: 1.7,
    italic: false,
  },
  build: {
    format: 'variable',
    hinted: false,
    familyName: 'Maple Mono',
    fontLineHeight: 1.0,
  },
  exportTarget: 'desktop',
}

export function PlaygroundView(props: PlaygroundViewProps): JSX.Element {
  const { locale, t } = useI18n()
  const location = useLocation()
  const navigate = useNavigate()
  const processor = props.processor ?? createWasmFontProcessor()
  const [hydrated, setHydrated] = createSignal(false)
  onSettled(() => {
    setHydrated(true)
  })

  // Reactive URL hydration: wait for client hydration to settle so SSG-prerendered
  // HTML matches cleanly, then explicit URL params take precedence over defaults across
  // SPA navigation, full-URL load, reload, and browser Back/Forward.
  const query = createMemo(() => fontConfigQuery(hydrated() ? location.search : ''))
  const urlConfig = createMemo(() => parseFontConfigFromParams(new URLSearchParams(query()), PLAYGROUND_DEFAULT_CONFIG))

  const [weight, setWeight] = createSignal(() => urlConfig().preview.weight)
  const [fontSize, setFontSize] = createSignal(() => urlConfig().preview.fontSize)
  // Editor CSS line-height (preview only).
  const [lineHeight, setLineHeight] = createSignal(() => urlConfig().preview.lineHeight)
  // Font vertical-metrics multiplier written into patched font tables (`1.0` = default).
  const [fontLineHeight, setFontLineHeight] = createSignal(() => urlConfig().build.fontLineHeight)
  const [italic, setItalic] = createSignal(() => urlConfig().preview.italic)
  const [width, setWidth] = createSignal<FontWidth>(() => urlConfig().selection.width)
  const [format, setFormat] = createSignal<ExportFontFormat>(() => urlConfig().build.format)
  const [hinted, setHinted] = createSignal(() => urlConfig().build.hinted)
  const [cjk, setCjk] = createSignal<CjkLocale>(() => urlConfig().selection.cjk)
  const [nerdFont, setNerdFont] = createSignal<NerdFontVariant>(() => urlConfig().selection.nerdFont)
  const [preference, setPreference] = createSignal<SelectionPreference>(() => ({
    format: urlConfig().build.format,
    hinted: urlConfig().build.hinted,
    nerdFont: urlConfig().selection.nerdFont,
  }))
  const [familyName, setFamilyName] = createSignal(() => urlConfig().build.familyName)
  const [standardZero, setStandardZero] = createSignal(false)
  const [removeTagLiga, setRemoveTagLiga] = createSignal(false)
  const [customTags, setCustomTags] = createSignal<CustomTagRule[]>([])
  const [legacyThinWeight, setLegacyThinWeight] = createSignal(false)
  const [weightMapping, setWeightMapping] = createSignal<Record<string, number>>({
    ...DEFAULT_WEIGHT_MAPPING,
  })
  const [releaseTag, setReleaseTag] = createSignal(DEFAULT_RELEASE_TAG)
  const [customMirror, setCustomMirror] = createSignal(DEFAULT_CORS_MIRRORS[0] ?? '')
  const [localFile, setLocalFile] = createSignal<File | null>(null)
  const [isCached, setIsCached] = createSignal(false)
  const [enabledFeatures, setEnabledFeatures] = createSignal<Set<string>>(() =>
    buildEffectiveFeatureSet(urlConfig()),
  )

  const [textPreset, setTextPreset] = createSignal<PlaygroundTextPresetId>('markdown')
  const [editedCode, setEditedCode] = createSignal<string | undefined>(undefined)
  const code = createMemo(() => {
    const edited = editedCode()
    if (edited !== undefined) return edited
    const preset = textPreset()
    if (preset === 'markdown') return loadPlaygroundMarkdown(locale())
    return preset === 'custom' ? '' : PLAYGROUND_TEXT_PRESETS[preset]
  })
  const [exportOpen, setExportOpen] = createSignal(false)
  const [exportInitialTab, setExportInitialTab] = createSignal<ExportDialogTab>('download')
  const [isDesktop, setIsDesktop] = createSignal(true)
  const { copiedKey, copy: copyText } = createCopyFeedback(1800)
  const [building, setBuilding] = createSignal(false)
  const [buildProgress, setBuildProgress] = createSignal<FontBuildProgress | null>(null)
  const [buildError, setBuildError] = createSignal<ExportDialogError | null>(null)
  const [buildWarnings, setBuildWarnings] = createSignal<readonly string[]>([])
  const [lastArtifact, setLastArtifact] = createSignal<FontBuildArtifact | null>(null)
  const [featureQuery, setFeatureQuery] = createSignal('')
  const [featureFilter, setFeatureFilter] = createSignal<FeatureFilter>('common')
  const [italicNotice, setItalicNotice] = createSignal<string | null>(null)

  let noticeTimer: number | undefined
  let activeAbort: AbortController | null = null
  let buildRunId = 0

  const applySelection = (partial: {
    width?: FontWidth
    format?: ExportFontFormat
    hinted?: boolean
    cjk?: CjkLocale
    nerdFont?: NerdFontVariant
  }) => {
    const prevPref = preference()
    const nextPref: SelectionPreference = {
      format: partial.format ?? prevPref.format,
      hinted: partial.hinted ?? prevPref.hinted,
      nerdFont: partial.nerdFont ?? prevPref.nerdFont,
    }
    if (
      partial.format !== undefined ||
      partial.hinted !== undefined ||
      partial.nerdFont !== undefined
    ) {
      setPreference(nextPref)
    }

    const explicitSource = partial.nerdFont === 'none' || acquisitionPlan().mode === 'cli-build'
    const normalized = resolveEffectiveSelectionWithPreference(
      nextPref,
      {
        width: partial.width ?? width(),
        cjk: partial.cjk ?? cjk(),
        nerdFont: partial.nerdFont ?? nerdFont(),
      },
      explicitSource,
    )
    setWidth(normalized.width)
    setFormat(normalized.format)
    setHinted(normalized.hinted)
    setCjk(normalized.cjk)
    setNerdFont(normalized.nerdFont)
  }

  const flashItalicNotice = (msg: string) => {
    setItalicNotice(msg)
    if (noticeTimer !== undefined) {
      window.clearTimeout(noticeTimer)
    }
    noticeTimer = window.setTimeout(() => setItalicNotice(null), 2600)
  }

  onSettled(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      const dialog = params.get(DIALOG_QUERY_KEY)
      if (dialog === 'build' || dialog === 'config' || dialog === 'cli') {
        setExportInitialTab(dialog === 'build' ? 'download' : dialog)
        setExportOpen(true)
        params.delete(DIALOG_QUERY_KEY)
        const nextSearch = params.toString()
        navigate(`${location.pathname}${nextSearch ? `?${nextSearch}` : ''}${location.hash}`, {
          replace: true,
          scroll: false,
        })
      }
    }
    return () => {
      if (noticeTimer !== undefined) {
        window.clearTimeout(noticeTimer)
      }
      buildRunId += 1
      activeAbort?.abort()
      processor.dispose?.()
    }
  })

  // Track desktop breakpoint so only one editor textarea is mounted at a time.
  onSettled(() => {
    if (typeof window === 'undefined') {
      return
    }
    const mq = window.matchMedia('(min-width: 1024px)')
    setIsDesktop(mq.matches)
    const onChange = (ev: MediaQueryListEvent) => setIsDesktop(ev.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  })

  const handleSelectPreset = (next: PlaygroundTextPresetId) => {
    setTextPreset(next)
    setEditedCode(undefined)
  }

  const featureSettings = createMemo(() => toFontFeatureSettings(enabledFeatures()))

  const unifiedConfig = createMemo<UnifiedFontConfig>(() => {
    const current = enabledFeatures()
    const isNorm = NORMAL_PRESET_FEATURES.every((id) => current.has(id))
    const extras = Array.from(current).filter((id) => {
      if (id === 'calt') return false
      if (isNorm && (NORMAL_PRESET_FEATURES as readonly string[]).includes(id)) return false
      return true
    })
    return {
      selection: {
        style: isNorm ? 'normal' : 'default',
        width: width(),
        cjk: cjk(),
        nerdFont: nerdFont(),
        ligature: current.has('calt'),
      },
      extraFeatures: extras.sort(),
      preview: {
        weight: weight(),
        fontSize: fontSize(),
        lineHeight: lineHeight(),
        italic: italic(),
      },
      build: {
        format: format(),
        hinted: hinted(),
        familyName: familyName().trim() || 'Maple Mono',
        fontLineHeight: fontLineHeight(),
      },
      exportTarget: urlConfig().exportTarget,
    }
  })

  const defaultQuery = fontConfigQuery(serializeFontConfigToParams(PLAYGROUND_DEFAULT_CONFIG).toString())

  // Keep the address bar synchronized with Playground configuration edits using replaceState
  // so reloads and copy-pasted URLs reflect the current state without creating history spam.
  createEffect(
    () => (hydrated() ? { cfg: unifiedConfig(), urlCfg: urlConfig(), search: location.search } : null),
    (state) => {
      if (!state) return
      const nextParams = serializeFontConfigToParams(state.cfg)
      const nextQuery = fontConfigQuery(nextParams.toString())
      const urlCfgQuery = fontConfigQuery(serializeFontConfigToParams(state.urlCfg).toString())
      if (nextQuery === urlCfgQuery) return

      const params = new URLSearchParams(state.search)
      for (const key of new URLSearchParams(fontConfigQuery(state.search)).keys()) {
        params.delete(key)
      }
      if (nextQuery !== defaultQuery) {
        for (const [key, value] of nextParams) {
          params.set(key, value)
        }
      }
      const nextSearch = params.toString()
      const currentSearch = state.search.startsWith('?') ? state.search.slice(1) : state.search
      if (nextSearch === currentSearch) return
      navigate(`${location.pathname}${nextSearch ? `?${nextSearch}` : ''}${location.hash}`, {
        replace: true,
        scroll: false,
      })
    },
  )

  const hasCustomWeightMapping = createMemo(() =>
    Object.entries(DEFAULT_WEIGHT_MAPPING).some(([k, v]) => weightMapping()[k] !== v),
  )

  const acquisitionPlan = createMemo(() =>
    resolveAcquisitionPlan(unifiedConfig(), releaseTag().trim() || DEFAULT_RELEASE_TAG, {
      hasAdvancedOverride:
        standardZero() ||
        removeTagLiga() ||
        customTags().length > 0 ||
        legacyThinWeight() ||
        hasCustomWeightMapping() ||
        localFile() !== null,
    }),
  )

  const toggleFeature = (feat: OpenTypeFeatureDef) => {
    let turningOn = false
    setEnabledFeatures((prev) => {
      const next = new Set(prev)
      if (next.has(feat.id)) {
        next.delete(feat.id)
      } else {
        next.add(feat.id)
        turningOn = true
      }
      return next
    })
    if (turningOn && feat.italicOnly && !italic()) {
      setItalic(true)
      flashItalicNotice(t('playground.italicAutoEnabled'))
    }
  }

  const isDefaultFeatures = () => {
    const feats = enabledFeatures()
    return feats.size === 1 && feats.has('calt')
  }

  const canReset = createMemo(
    () =>
      weight() !== PLAYGROUND_DEFAULT_CONFIG.preview.weight ||
      fontSize() !== PLAYGROUND_DEFAULT_CONFIG.preview.fontSize ||
      lineHeight() !== PLAYGROUND_DEFAULT_CONFIG.preview.lineHeight ||
      fontLineHeight() !== PLAYGROUND_DEFAULT_CONFIG.build.fontLineHeight ||
      italic() !== PLAYGROUND_DEFAULT_CONFIG.preview.italic ||
      width() !== PLAYGROUND_DEFAULT_CONFIG.selection.width ||
      format() !== PLAYGROUND_DEFAULT_CONFIG.build.format ||
      hinted() !== PLAYGROUND_DEFAULT_CONFIG.build.hinted ||
      cjk() !== PLAYGROUND_DEFAULT_CONFIG.selection.cjk ||
      nerdFont() !== PLAYGROUND_DEFAULT_CONFIG.selection.nerdFont ||
      familyName() !== PLAYGROUND_DEFAULT_CONFIG.build.familyName ||
      standardZero() ||
      removeTagLiga() ||
      customTags().length > 0 ||
      legacyThinWeight() ||
      hasCustomWeightMapping() ||
      localFile() !== null ||
      !isDefaultFeatures() ||
      featureQuery() !== '' ||
      featureFilter() !== 'common' ||
      buildProgress() !== null ||
      buildError() !== null ||
      buildWarnings().length > 0 ||
      lastArtifact() !== null ||
      Boolean(hydrated() && location.search),
  )

  const resetAll = () => {
    if (!canReset()) return
    buildRunId += 1
    activeAbort?.abort()
    setBuilding(false)
    setWeight(400)
    setFontSize(16)
    setLineHeight(1.7)
    setFontLineHeight(1.0)
    setItalic(false)
    setPreference({ format: 'variable', hinted: false, nerdFont: 'default' })
    applySelection({
      width: 'default',
      format: 'variable',
      hinted: false,
      cjk: 'none',
      nerdFont: 'default',
    })
    setFamilyName('Maple Mono')
    setStandardZero(false)
    setRemoveTagLiga(false)
    setCustomTags([])
    setLegacyThinWeight(false)
    setWeightMapping({ ...DEFAULT_WEIGHT_MAPPING })
    setLocalFile(null)
    setEnabledFeatures(new Set(['calt']))
    setFeatureQuery('')
    setFeatureFilter('common')
    setBuildProgress(null)
    setBuildError(null)
    setBuildWarnings([])
    setLastArtifact(null)
    if (location.search) {
      navigate(location.pathname, { replace: true })
    }
  }

  const buildShareUrl = (): string => {
    const params = serializeFontConfigToParams(unifiedConfig())
    const qs = params.toString()
    return qs
      ? `${window.location.origin}${window.location.pathname}?${qs}`
      : `${window.location.origin}${window.location.pathname}`
  }

  const handleShare = async () => {
    if (typeof window === 'undefined') {
      return
    }
    const url = buildShareUrl()
    await copyText('share', url)
  }

  const resolvedArchive = createMemo(() =>
    resolveReleaseArchive(
      {
        width: width(),
        format: format(),
        hinted: hinted(),
        cjk: cjk(),
        nerdFont: nerdFont(),
      },
      releaseTag().trim() || DEFAULT_RELEASE_TAG,
    ),
  )

  const buildOptions = createMemo<FontBuildOptions>(() => {
    const current = enabledFeatures()
    const freezeFeatures = Array.from(current)
      .filter((id) => id !== 'calt')
      .sort()
    return {
      familyName: familyName().trim() || 'Maple Mono',
      normalPreset: unifiedConfig().selection.style === 'normal',
      width: width(),
      includeItalic: true,
      ligature: current.has('calt'),
      freezeFeatures,
      lineHeight: Number(fontLineHeight().toFixed(2)),
      format: format(),
      hinted: hinted(),
      cjk: cjk(),
      nerdFont: nerdFont(),
      standardZero: standardZero(),
      removeTagLiga: removeTagLiga(),
      customTags: customTags(),
      legacyThinWeightClass: legacyThinWeight(),
      weightMapping: weightMapping(),
      releaseTag: releaseTag().trim() || DEFAULT_RELEASE_TAG,
      customMirror: customMirror().trim() || undefined,
      localFile: localFile(),
    }
  })

  const configJson = createMemo(() => toBuildConfigJson(buildOptions()))
  const cliCommand = createMemo(() => toBuildCliCommand(buildOptions()))

  const buildOptionsKey = createMemo(() => {
    const opts = buildOptions()
    return JSON.stringify({
      familyName: opts.familyName,
      normalPreset: opts.normalPreset,
      width: opts.width,
      ligature: opts.ligature,
      freezeFeatures: opts.freezeFeatures,
      lineHeight: opts.lineHeight,
      format: opts.format,
      hinted: opts.hinted,
      cjk: opts.cjk,
      nerdFont: opts.nerdFont,
      standardZero: opts.standardZero,
      removeTagLiga: opts.removeTagLiga,
      customTags: opts.customTags,
      legacyThinWeightClass: opts.legacyThinWeightClass,
      weightMapping: opts.weightMapping,
      releaseTag: opts.releaseTag,
      customMirror: opts.customMirror,
      localFile: opts.localFile ? `${opts.localFile.name}:${opts.localFile.size}:${opts.localFile.lastModified}` : null,
    })
  })

  // Clear stale build error/progress/artifact whenever build-affecting options change.
  let previousBuildKey = ''
  createEffect(
    () => buildOptionsKey(),
    (key) => {
      if (!previousBuildKey) {
        previousBuildKey = key
        return
      }
      if (key === previousBuildKey) return
      previousBuildKey = key
      if (!building()) {
        setBuildError(null)
        setBuildProgress(null)
        setBuildWarnings([])
        setLastArtifact(null)
      }
    },
  )

  // Check whether the currently resolved remote archive is already cached locally.
  createEffect(
    () => (hydrated() && exportOpen() && !localFile() ? resolvedArchive().githubUrl : null),
    (url) => {
      if (!url) {
        setIsCached(false)
        return
      }
      let cancelled = false
      void hasCachedArchive(url).then((hit) => {
        if (!cancelled) setIsCached(hit)
      })
      return () => {
        cancelled = true
      }
    },
  )

  const handleWeightChange = (key: string, value: number) => {
    setWeightMapping((prev) => ({ ...prev, [key]: value }))
  }

  const triggerBuild = async () => {
    if (building()) {
      return
    }
    activeAbort?.abort()
    const runId = ++buildRunId
    const controller = new AbortController()
    activeAbort = controller
    const opts = buildOptions()
    setBuilding(true)
    setBuildError(null)
    setBuildWarnings([])
    setLastArtifact(null)
    setBuildProgress({
      stage: 'checking',
      percent: null,
      message: '',
    })
    try {
      const artifact = await processor.build(
        opts,
        (prog) => {
          if (runId !== buildRunId) return
          setBuildProgress(prog)
        },
        controller.signal,
      )
      if (runId !== buildRunId) return
      setBuildWarnings(artifact.warnings)
      setLastArtifact(artifact)
      setIsCached(true)
      triggerArtifactDownload(artifact)
    } catch (error) {
      if (runId !== buildRunId) return
      if (error instanceof DOMException && error.name === 'AbortError') {
        setBuildProgress(null)
        return
      }
      const nextErr: ExportDialogError =
        error instanceof FontBuildError
          ? { kind: error.kind, technicalDetails: error.technicalDetails }
          : {
              kind: 'patch',
              technicalDetails: error instanceof Error ? error.message : String(error),
            }
      setBuildError(nextErr)
      setBuildProgress(null)
    } finally {
      if (runId === buildRunId) {
        if (activeAbort === controller) {
          activeAbort = null
        }
        setBuilding(false)
      }
    }
  }

  const handleRedownload = () => {
    const artifact = lastArtifact()
    if (artifact) {
      triggerArtifactDownload(artifact)
    }
  }

  const cancelBuild = () => {
    buildRunId += 1
    activeAbort?.abort()
    activeAbort = null
    setBuilding(false)
    setBuildProgress(null)
  }

  return (
    <div class="flex h-full min-h-0 w-full flex-col gap-2.5 overflow-hidden px-3 pt-2.5 pb-0 sm:gap-3 sm:px-6 lg:px-7 lg:py-4">
      {/* Workbench header: title + mobile typography summary / desktop Export CTA */}
      <div class="flex shrink-0 items-center justify-between gap-3 py-0.5">
        <div class="flex min-w-0 flex-1 items-center gap-3">
          <div class="playground-title flex shrink-0 items-center gap-2 pl-3 sm:pl-6">
            <span class="size-2 shrink-0 rounded-full bg-accent" />
            <h1 class="m-0 truncate font-mono text-base font-bold tracking-tight text-ink sm:text-lg">
              {t('playground.title')}
            </h1>
          </div>

          <div class="flex min-w-0 flex-1 flex-wrap items-center justify-end gap-x-2.5 gap-y-1 pr-1 font-mono text-xs leading-none tabular-nums text-subtle sm:(gap-x-4 text-sm) lg:hidden">
            <span
              class="inline-flex items-center gap-1 whitespace-nowrap sm:gap-1.5"
              title={`${t('specimen.weight')}: ${weight()}`}
              aria-label={`${t('specimen.weight')}: ${weight()}`}
            >
              <span aria-hidden="true" class="i-lucide-bold text-xs text-accent-ink/80 sm:text-sm" />
              <span class="font-semibold text-accent-ink">{weight()}</span>
            </span>
            <span
              class="inline-flex items-center gap-1 whitespace-nowrap sm:gap-1.5"
              title={`${t('playground.size')}: ${fontSize()}px`}
              aria-label={`${t('playground.size')}: ${fontSize()}px`}
            >
              <span aria-hidden="true" class="i-lucide-a-large-small text-xs text-accent-alt/85 sm:text-sm" />
              <span class="font-semibold text-accent-alt">{fontSize()}px</span>
            </span>
            <span
              class="inline-flex items-center gap-1 whitespace-nowrap sm:gap-1.5"
              title={`${t('playground.lineHeight')}: ${lineHeight().toFixed(1)}`}
              aria-label={`${t('playground.lineHeight')}: ${lineHeight().toFixed(1)}`}
            >
              <span aria-hidden="true" class="i-lucide-line-height text-xs text-syn-func/85 sm:text-sm" />
              <span class="font-semibold text-syn-func">{lineHeight().toFixed(1)}</span>
            </span>
            <Show when={italic()}>
              <span
                class="inline-flex items-center text-syn-type"
                title={t('specimen.italic')}
                aria-label={t('specimen.italic')}
              >
                <span aria-hidden="true" class="i-lucide-italic text-xs sm:text-sm" />
              </span>
            </Show>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setExportOpen(true)}
          class="hidden h-8 shrink-0 cursor-pointer items-center justify-center gap-2 rounded-full border border-accent-alt bg-accent-alt px-4 font-mono text-xs font-semibold text-cta-ink transition-colors hover:opacity-90 focus-visible:(outline-2 outline-accent-alt outline-offset-2) lg:inline-flex"
        >
          <span class="i-lucide-hammer text-sm" />
          <span>{t('playground.buildShortBtn')}</span>
        </button>
      </div>

      {/* Shared Export / Build dialog (triggered from desktop header or mobile bottom bar) */}
      <DialogRoot open={exportOpen()} onOpenChange={setExportOpen}>
        <DialogContent
          title={t('playground.exportTitle')}
          hideTitle
          size="export"
        >
          <ExportDialogContent
            initialTab={exportInitialTab()}
            width={width()}
            format={format()}
            onFormatChange={(nextFormat) => applySelection({ format: nextFormat })}
            cjk={cjk()}
            onCjkChange={(nextCjk) => applySelection({ cjk: nextCjk })}
            nerdFont={nerdFont()}
            onNerdFontChange={(nextNf) => applySelection({ nerdFont: nextNf })}
            hinted={hinted()}
            setHinted={(nextHinted) => applySelection({ hinted: nextHinted })}
            familyName={familyName()}
            setFamilyName={setFamilyName}
            fontLineHeight={fontLineHeight()}
            setFontLineHeight={setFontLineHeight}
            standardZero={standardZero()}
            setStandardZero={setStandardZero}
            removeTagLiga={removeTagLiga()}
            setRemoveTagLiga={setRemoveTagLiga}
            customTags={customTags()}
            setCustomTags={setCustomTags}
            legacyThinWeight={legacyThinWeight()}
            setLegacyThinWeight={setLegacyThinWeight}
            weightMapping={weightMapping()}
            onWeightChange={handleWeightChange}
            onResetWeights={() => setWeightMapping({ ...DEFAULT_WEIGHT_MAPPING })}
            releaseTag={releaseTag()}
            setReleaseTag={setReleaseTag}
            customMirror={customMirror()}
            setCustomMirror={setCustomMirror}
            localFile={localFile()}
            setLocalFile={setLocalFile}
            isCached={isCached()}
            resolvedArchive={resolvedArchive()}
            unifiedConfig={unifiedConfig()}
            acquisitionPlan={acquisitionPlan()}
            buildOptions={buildOptions()}
            configJson={configJson()}
            cliCommand={cliCommand()}
            copiedKey={copiedKey()}
            onCopy={copyText}
            building={building()}
            progress={buildProgress()}
            buildError={buildError()}
            warnings={buildWarnings()}
            lastArtifact={lastArtifact()}
            onBuild={triggerBuild}
            onRedownload={handleRedownload}
            onCancel={cancelBuild}
          />
        </DialogContent>
      </DialogRoot>

      {/* Main full-height resizable split workbench */}
      <Show
        when={isDesktop()}
        fallback={
          <div class="flex min-h-0 flex-1 flex-col">
            <PlaygroundEditorCard
              weight={weight()}
              setWeight={setWeight}
              fontSize={fontSize()}
              setFontSize={setFontSize}
              lineHeight={lineHeight()}
              setLineHeight={setLineHeight}
              width={width()}
              setWidth={(nextWidth) => applySelection({ width: nextWidth })}
              cjk={cjk()}
              nerdFont={nerdFont()}
              italic={italic()}
              setItalic={setItalic}
              code={code()}
              setCode={setEditedCode}
              textPreset={textPreset()}
              onSelectPreset={handleSelectPreset}
              onShare={handleShare}
              onReset={resetAll}
              canReset={canReset()}
              shareCopied={copiedKey() === 'share'}
              placeholder={t('playground.customPlaceholder')}
              featureSettings={featureSettings()}
            />
          </div>
        }
      >
        <Resizable.Root
          orientation="horizontal"
          defaultValue={{ editor: 64, features: 36 }}
          class="flex min-h-0 w-full flex-1"
        >
          <Resizable.Panel id="editor" min={40} max={80} class="flex min-h-0 min-w-0 flex-col">
            <PlaygroundEditorCard
              weight={weight()}
              setWeight={setWeight}
              fontSize={fontSize()}
              setFontSize={setFontSize}
              lineHeight={lineHeight()}
              setLineHeight={setLineHeight}
              width={width()}
              setWidth={(nextWidth) => applySelection({ width: nextWidth })}
              cjk={cjk()}
              nerdFont={nerdFont()}
              italic={italic()}
              setItalic={setItalic}
              code={code()}
              setCode={setEditedCode}
              textPreset={textPreset()}
              onSelectPreset={handleSelectPreset}
              onShare={handleShare}
              onReset={resetAll}
              canReset={canReset()}
              shareCopied={copiedKey() === 'share'}
              placeholder={t('playground.customPlaceholder')}
              featureSettings={featureSettings()}
            />
          </Resizable.Panel>

          <Resizable.Handle
            aria-label="Resize editor and OpenType features panels"
            class="group relative mx-1 flex w-2.5 shrink-0 cursor-ew-resize items-center justify-center rounded-full outline-none transition-colors duration-150 hover:bg-accent-soft data-[active]:bg-accent-soft data-[dragging]:bg-accent-soft focus-visible:(ring-2 ring-accent)"
          >
            <span
              aria-hidden="true"
              class="h-12 w-[3px] rounded-full bg-border-strong transition-colors duration-150 group-hover:bg-accent group-data-[active]:bg-accent group-data-[dragging]:bg-accent"
            />
          </Resizable.Handle>

          <Resizable.Panel id="features" min={20} max={60} class="flex min-h-0 min-w-0 flex-col">
            <aside class="specimen-card flex min-h-0 flex-1 flex-col overflow-hidden">
              <FeaturesPanelContent
                query={featureQuery()}
                setQuery={setFeatureQuery}
                filter={featureFilter()}
                setFilter={setFeatureFilter}
                enabledFeatures={enabledFeatures()}
                italic={italic()}
                italicNotice={italicNotice()}
                onEnableItalic={() => setItalic(true)}
                onToggleFeature={toggleFeature}
              />
            </aside>
          </Resizable.Panel>
        </Resizable.Root>
      </Show>

      {/* Mobile bottom thumb bar */}
      <nav
        aria-label="Playground actions"
        class="-mx-3 mt-0.5 grid shrink-0 grid-cols-3 gap-1 border-t border-border bg-surface-elevated/95 px-2 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] backdrop-blur-md sm:-mx-6 lg:hidden"
      >
        <DialogRoot>
          <DialogTrigger class="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-sm py-1.5 font-mono text-xs text-muted transition-colors hover:(bg-surface text-ink) active:bg-surface">
            <span class="i-lucide-sliders-horizontal text-base" />
            <span class="truncate">{t('playground.controlsBtn')}</span>
          </DialogTrigger>
          <DialogContent
            title={t('playground.controlsBtn')}
            size="features"
          >
            <TypographyControlsContent
              weight={weight()}
              setWeight={setWeight}
              fontSize={fontSize()}
              setFontSize={setFontSize}
              lineHeight={lineHeight()}
              setLineHeight={setLineHeight}
              width={width()}
              setWidth={(nextWidth) => applySelection({ width: nextWidth })}
              cjk={cjk()}
              italic={italic()}
              setItalic={setItalic}
            />
          </DialogContent>
        </DialogRoot>

        <DialogRoot>
          <DialogTrigger class="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-sm py-1.5 font-mono text-xs text-muted transition-colors hover:(bg-surface text-ink) active:bg-surface">
            <span class="relative inline-flex">
              <span class="i-lucide-sparkles text-base" />
              <Show when={enabledFeatures().size > 0}>
                <span class="absolute -top-1.5 -right-2.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-accent-alt px-1 font-mono text-[10px] font-semibold leading-none tabular-nums text-surface-elevated">
                  {enabledFeatures().size}
                </span>
              </Show>
            </span>
            <span class="truncate">{t('playground.featuresBtn')}</span>
          </DialogTrigger>
          <DialogContent
            title={t('playground.featuresTitle')}
            size="features"
            class="dialog-max-h flex flex-col overflow-hidden"
          >
            <div class="-mx-4 -mb-4 flex min-h-0 flex-1 flex-col overflow-hidden sm:-mx-6 sm:-mb-6">
              <FeaturesPanelContent
                query={featureQuery()}
                setQuery={setFeatureQuery}
                filter={featureFilter()}
                setFilter={setFeatureFilter}
                enabledFeatures={enabledFeatures()}
                italic={italic()}
                italicNotice={italicNotice()}
                onEnableItalic={() => setItalic(true)}
                onToggleFeature={toggleFeature}
                inDialog
              />
            </div>
          </DialogContent>
        </DialogRoot>

        <button
          type="button"
          onClick={() => setExportOpen(true)}
          class="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-sm py-1.5 font-mono text-xs font-semibold text-accent-alt transition-colors hover:bg-accent-alt-soft active:bg-accent-alt-soft"
        >
          <span class="i-lucide-hammer text-base" />
          <span class="truncate">{t('playground.buildShortBtn')}</span>
        </button>
      </nav>
    </div>
  )
}
