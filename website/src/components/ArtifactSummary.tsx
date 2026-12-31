import type { JSX } from '@solidjs/web'
import { createMemo, createSignal, For, Show } from 'solid-js'

import { useI18n } from '../i18n'
import type { AdvancedOverrideKey, ArtifactSummaryData } from '../lib/artifact-summary'
import { formatFileSize } from '../lib/release-matrix'

export interface ArtifactSummaryProps {
  summary: ArtifactSummaryData
  fontLineHeight: number
}

const MAX_VISIBLE_FEATURES = 6

export function ArtifactSummary(props: ArtifactSummaryProps): JSX.Element {
  const { t } = useI18n()
  const [showAllFeatures, setShowAllFeatures] = createSignal(false)

  const sizeText = createMemo(() => formatFileSize(props.summary.sizeBytes))

  const widthLabel = createMemo(() => {
    if (props.summary.width === 'narrow') return t('specimen.widthNarrow')
    if (props.summary.width === 'slim') return t('specimen.widthSlim')
    return t('specimen.widthDefault')
  })

  const overrideLabels = createMemo(() => {
    const map: Record<AdvancedOverrideKey, string> = {
      familyName: t('playground.overrideFamily'),
      fontLineHeight: `${t('playground.overrideLineHeight')} ${props.fontLineHeight.toFixed(2)}×`,
      standardZero: t('playground.overrideStandardZero'),
      legacyThinWeight: t('playground.overrideLegacyWeight'),
      weightMapping: t('playground.overrideWeightMap'),
      localFile: t('playground.localBadge'),
    }
    return props.summary.advancedOverrides
      .filter((key) => key !== 'localFile')
      .map((key) => map[key])
  })

  // Only show metadata not already displayed in the Format / Charset / Nerd Font selectors below.
  const specLine = createMemo(() => {
    const parts: string[] = [widthLabel()]
    if (props.summary.hinted && props.summary.format === 'ttf') {
      parts.push('Hinting')
    }
    if (!props.summary.ligature) parts.push(t('choose.summaryLigatureOff'))
    if (props.summary.style === 'normal') parts.push(t('choose.normalStyle'))
    parts.push(props.summary.releaseTag)
    return parts.join(' · ')
  })

  const visibleFeatures = createMemo(() => {
    const list = props.summary.modifiedFeatures
    if (showAllFeatures() || list.length <= MAX_VISIBLE_FEATURES) {
      return list
    }
    return list.slice(0, MAX_VISIBLE_FEATURES)
  })

  const hiddenFeatureCount = createMemo(() =>
    Math.max(0, props.summary.modifiedFeatures.length - MAX_VISIBLE_FEATURES),
  )

  return (
    <div class="flex flex-col gap-0.5 border-b border-border px-3 pb-2.5">
      <div class="flex h-7 items-baseline justify-between gap-3">
        <div class="flex min-w-0 items-center gap-2">
          <h3 class="m-0 truncate font-mono text-base font-bold tracking-tight text-ink sm:text-lg">
            {props.summary.familyName}
          </h3>
          <Show when={props.summary.channel === 'beta'}>
            <span class="shrink-0 rounded-full bg-accent-soft px-1.5 py-0.5 font-mono text-xs font-medium text-accent-ink">
              {t('choose.beta')}
            </span>
          </Show>
        </div>

        <div class="flex shrink-0 items-center gap-1.5 font-mono tabular-nums">
          <Show when={props.summary.sizeKind === 'cached'}>
            <span class="rounded-full bg-accent-alt-soft px-1.5 py-0.5 text-xs text-accent-alt">
              {t('playground.cachedBadge')}
            </span>
          </Show>
          <Show when={props.summary.sizeKind === 'local'}>
            <span class="rounded-full bg-surface-elevated px-1.5 py-0.5 text-xs text-muted">
              {t('playground.localBadge')}
            </span>
          </Show>
          <Show when={sizeText()}>
            <span class="whitespace-nowrap text-sm font-semibold text-ink">
              {sizeText()}
            </span>
          </Show>
        </div>
      </div>

      {/* Single fixed-height row: pinned metadata left + independently scrollable chips right */}
      <div class="flex h-6 flex-nowrap items-center gap-3 font-mono text-xs">
        <span class="shrink-0 leading-normal text-muted">
          {specLine()}
        </span>
        <div class="no-scrollbar flex min-w-0 flex-1 flex-nowrap items-center gap-1.5 overflow-x-auto">
          <For each={visibleFeatures()}>
            {(tag) => (
              <span class="shrink-0 rounded-xs bg-accent-alt-soft px-1.5 py-0.5 text-accent-alt">
                {tag}
              </span>
            )}
          </For>
          <Show when={hiddenFeatureCount() > 0 && !showAllFeatures()}>
            <button
              type="button"
              onClick={() => setShowAllFeatures(true)}
              class="shrink-0 cursor-pointer rounded-xs bg-surface px-1.5 py-0.5 text-muted hover:text-ink"
            >
              +{hiddenFeatureCount()}
            </button>
          </Show>
          <For each={overrideLabels()}>
            {(label) => (
              <span class="shrink-0 rounded-xs bg-surface px-1.5 py-0.5 text-muted">
                {label}
              </span>
            )}
          </For>
          <Show when={props.summary.isLargeDownload}>
            <span class="shrink-0 text-warning-ink">
              {t('playground.largeDownloadHint')}
            </span>
          </Show>
        </div>
      </div>
    </div>
  )
}
