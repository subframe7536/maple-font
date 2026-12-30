import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import { NORMAL_PRESET_FEATURES } from '../data/features'
import { NORMAL_PRESET_LINES } from '../data/showcase'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { withBase } from '../lib/base-path'
import { SectionHeader, Tooltip, TooltipContent, TooltipTrigger } from './ui'

const NORMAL_SETTINGS = `"calt" 1, ${NORMAL_PRESET_FEATURES.map((id) => `"${id}" 1`).join(', ')}`

interface PresetFeatureItem {
  id: string
  sample: string
  italic?: boolean
  needsCalt?: boolean
}

interface PresetFeatureGroup {
  labelKey: 'preset.groupShared' | 'preset.groupRegular' | 'preset.groupItalic'
  items: readonly PresetFeatureItem[]
}

const PRESET_FEATURE_GROUPS: readonly PresetFeatureGroup[] = [
  {
    labelKey: 'preset.groupShared',
    items: [
      { id: 'zero', sample: '0' },
      { id: 'cv01', sample: '@&Q', needsCalt: true },
      { id: 'cv61', sample: ',;', needsCalt: true },
      { id: 'cv62', sample: '?', needsCalt: true },
      { id: 'cv65', sample: '&', needsCalt: true },
      { id: 'cv67', sample: '|', needsCalt: true },
    ],
  },
  {
    labelKey: 'preset.groupRegular',
    items: [
      { id: 'cv02', sample: 'a' },
      { id: 'cv04', sample: 'l' },
      { id: 'cv05', sample: 'g' },
      { id: 'cv08', sample: 'r' },
      { id: 'cv10', sample: 'Zz' },
      { id: 'cv11', sample: 'f' },
    ],
  },
  {
    labelKey: 'preset.groupItalic',
    items: [
      { id: 'cv31', sample: 'a', italic: true },
      { id: 'cv33', sample: 'ij', italic: true },
      { id: 'cv34', sample: 'k', italic: true },
      { id: 'cv35', sample: 'l', italic: true },
      { id: 'cv38', sample: 'g', italic: true },
      { id: 'cv47', sample: 'f', italic: true },
    ],
  },
]

function renderFeatureSetting(item: PresetFeatureItem, enabled: 0 | 1): string {
  return item.needsCalt
    ? `"calt" 1, "${item.id}" ${enabled}`
    : `"${item.id}" ${enabled}`
}

function renderAiInlineText(
  template: string,
  guideLabel: string,
  guideHref: string,
  copyLabel: string,
  onCopy: () => void,
): JSX.Element {
  const parts = template.split(/(\{guide\}|\{copy\})/)
  return (
    <For each={parts}>
      {(part) => {
        if (part === '{guide}') {
          return (
            <a
              href={guideHref}
              target="_blank"
              rel="noreferrer"
              class="text-ink underline decoration-border-strong underline-offset-4 transition-colors hover:(text-accent-ink decoration-accent)"
            >
              {guideLabel}
            </a>
          )
        }
        if (part === '{copy}') {
          return (
            <button
              type="button"
              onClick={onCopy}
              class="cursor-pointer font-mono text-xs text-accent-ink underline decoration-accent/50 underline-offset-4 transition-colors hover:decoration-accent"
            >
              {copyLabel}
            </button>
          )
        }
        return <>{part}</>
      }}
    </For>
  )
}

function PresetDiffCode(props: { variant: 'default' | 'normal'; featureSettings: string }): JSX.Element {
  const highlightClass = () =>
    props.variant === 'default'
      ? 'rounded-xs bg-diff-default-bg text-diff-default-ink'
      : 'rounded-xs bg-diff-normal-bg text-diff-normal-ink'

  return (
    <pre
      class="maple-editor-code m-0 overflow-x-auto bg-transparent p-0 font-mono text-base leading-relaxed"
      style={{ 'font-feature-settings': props.featureSettings }}
    >
      <code style={{ 'font-feature-settings': props.featureSettings }}>
        <For each={NORMAL_PRESET_LINES}>
          {(line) => (
            <div class="min-h-[1.6em] whitespace-pre">
              <For each={line}>
                {(seg) => (
                  <span
                    class={[
                      { italic: Boolean(seg.italic) },
                      seg.changed ? highlightClass() : 'text-muted',
                    ]}
                  >
                    {seg.text}
                  </span>
                )}
              </For>
            </div>
          )}
        </For>
      </code>
    </pre>
  )
}

export function NormalPresetSection(): JSX.Element {
  const { locale, t } = useI18n()
  const [copiedPrompt, setCopiedPrompt] = createSignal(false)

  const handleCopyPrompt = async () => {
    const origin = typeof window === 'undefined' ? '' : window.location.origin
    const url = `${origin}${withBase('/custom.md')}`
    const prompt = t('preset.aiPromptTemplate').replace('{url}', url)
    try {
      await navigator.clipboard.writeText(prompt)
      setCopiedPrompt(true)
      window.setTimeout(() => setCopiedPrompt(false), 1800)
    } catch {
      // Clipboard API may be unavailable on non-secure origins.
    }
  }

  return (
    <section id="presets" class="editorial-section">
      <div class="section-shell grid grid-cols-1 items-start gap-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:gap-16">
        <div>
          <SectionHeader
            eyebrow={t('preset.eyebrow')}
            title={t('preset.title')}
          />

          <p class="inview-1 mt-4 font-mono text-xs leading-relaxed text-muted">
            {renderAiInlineText(
              t('preset.aiInlinePrompt'),
              t('preset.aiInlineGuide'),
              withBase('/custom.md'),
              copiedPrompt() ? t('preset.copiedPrompt') : t('preset.aiInlineCopy'),
              handleCopyPrompt,
            )}
          </p>

          <div class="inview-1 mt-5 flex flex-wrap items-center gap-3">
            <a
              href={`${buildChoosePath(locale())}?st=normal`}
              class="pill-secondary h-9 px-4 text-xs"
            >
              <span class="i-lucide-download text-sm" />
              <span>{t('preset.getNormal')}</span>
            </a>
            <a
              href={`${buildPlaygroundPath(locale())}?st=normal`}
              class="pill-accent-alt h-9 px-4 text-xs"
            >
              <span>{t('preset.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-sm" />
            </a>
          </div>

          <div class="inview-2 mt-8 space-y-8 border-t border-border pt-6">
            <For each={PRESET_FEATURE_GROUPS}>
              {(group) => (
                <div class="space-y-3">
                  <h3 class="m-0 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
                    {t(group.labelKey)}
                  </h3>
                  <div class="grid grid-cols-2 gap-x-5 gap-y-3.5 sm:grid-cols-3">
                    <For each={group.items}>
                      {(item) => (
                        <Tooltip>
                          <TooltipTrigger
                            type="button"
                            aria-label={`${item.id}: ${t(`featureLabels.${item.id}`)}`}
                            class="flex cursor-help flex-col items-start gap-1 text-left"
                          >
                            <span class="font-mono text-xs text-subtle">{item.id}</span>
                            <span
                              aria-hidden="true"
                              class="flex items-baseline gap-2.5 font-mono text-xl font-medium leading-none"
                            >
                              <span
                                class={['text-ink', { italic: Boolean(item.italic) }]}
                                style={{ 'font-feature-settings': renderFeatureSetting(item, 0) }}
                              >
                                {item.sample}
                              </span>
                              <span
                                class={['text-accent-alt', { italic: Boolean(item.italic) }]}
                                style={{ 'font-feature-settings': renderFeatureSetting(item, 1) }}
                              >
                                {item.sample}
                              </span>
                            </span>
                          </TooltipTrigger>
                          <TooltipContent>
                            <span class="font-bold">{item.id}</span>
                            {' · '}
                            {t(`featureLabels.${item.id}`)}
                          </TooltipContent>
                        </Tooltip>
                      )}
                    </For>
                  </div>
                </div>
              )}
            </For>
          </div>
        </div>

        {/* Vertical stacked comparison cards with exact Default vs Normal OpenType settings */}
        <div class="flex flex-col gap-5">
          <div class="inview-1 rounded-lg border border-border bg-surface/80 p-6 sm:p-7">
            <div class="mb-4 flex items-center justify-between gap-2 border-b border-border/70 pb-3">
              <span class="font-mono text-sm font-semibold text-ink">
                {t('preset.defaultLabel')}
              </span>
              <span class="rounded-full bg-diff-default-bg px-2.5 py-0.5 font-mono text-xs font-medium text-diff-default-ink">
                {t('preset.defaultBadge')}
              </span>
            </div>
            <PresetDiffCode variant="default" featureSettings='"calt" 1' />
          </div>

          <div class="inview-2 rounded-lg border border-border bg-surface/80 p-6 sm:p-7">
            <div class="mb-4 flex items-center justify-between gap-2 border-b border-border/70 pb-3">
              <span class="font-mono text-sm font-semibold text-ink">
                {t('preset.normalLabel')}
              </span>
              <span class="rounded-full bg-diff-normal-bg px-2.5 py-0.5 font-mono text-xs font-medium text-diff-normal-ink">
                {t('preset.normalBadge')}
              </span>
            </div>
            <PresetDiffCode variant="normal" featureSettings={NORMAL_SETTINGS} />
          </div>
        </div>
      </div>
    </section>
  )
}
