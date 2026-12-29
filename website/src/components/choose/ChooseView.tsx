import { useLocation, useNavigate } from '@solidjs/router'
import { Stepper } from 'brace-ui/stepper'
import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createMemo, createSignal, onSettled } from 'solid-js'

import {
  cjkFontFamily,
  type CjkLocale,
  type FontWidth,
  NORMAL_PRESET_FEATURES,
  toFontFeatureSettings,
  widthFontFamily,
} from '../../data/features'
import { buildPackageRecipes } from '../../data/install-recipes'
import { CHOOSE_PREVIEW_SAMPLES } from '../../data/samples'
import { buildPlaygroundPath, useI18n } from '../../i18n'
import { resolveAcquisitionPlan } from '../../lib/acquisition'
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
import { CodeHighlight } from '../CodeHighlight'
import { PillTab, PillTabsList, Slider, Switch, TabsPanel, TabsRoot } from '../ui'

type ChooseStepId = 'welcome' | 'style' | 'width' | 'language' | 'icons' | 'details' | 'get'
type PreviewMode = 'agent' | 'markdown' | 'code' | 'terminal'
type GetTab = 'download' | 'package' | 'apps' | 'manual'

const STEPS: readonly ChooseStepId[] = [
  'welcome',
  'style',
  'width',
  'language',
  'icons',
  'details',
  'get',
]

const WIDTH_ITEMS: readonly { id: FontWidth; units: number; emRatio: number }[] = [
  { id: 'default', units: 600, emRatio: 0.6 },
  { id: 'narrow', units: 550, emRatio: 0.55 },
  { id: 'slim', units: 500, emRatio: 0.5 },
]

const LANGUAGE_ITEMS: readonly { id: CjkLocale; label: string; sample: string; code: string }[] = [
  { id: 'none', label: 'Latin Only', sample: 'Hello, Maple Mono! => 0123', code: 'EN' },
  { id: 'cn', label: '简体中文', sample: '你好，世界！2:1 对齐', code: 'CN' },
  { id: 'tc', label: '繁體中文', sample: '你好，世界！2:1 對齊', code: 'TC' },
  { id: 'jp', label: '日本語', sample: 'こんにちは世界！2:1 整列', code: 'JP' },
  { id: 'kr', label: '한국어', sample: '안녕하세요! 2:1 정렬', code: 'KR' },
]

const DETAIL_TOGGLES: readonly {
  id: string
  sample: string
  acquisition: 'prebuilt' | 'app-config' | 'custom'
  italicOnly?: boolean
  requiresCalt?: boolean
}[] = [
  { id: 'zero', sample: '0 0xA12', acquisition: 'app-config' },
  { id: 'cv01', sample: '@ $ & % Q', acquisition: 'app-config' },
  { id: 'cv02', sample: 'alpha', acquisition: 'app-config' },
  { id: 'cv04', sample: 'list 1Il', acquisition: 'app-config' },
  { id: 'cv05', sample: 'glyph', acquisition: 'app-config' },
  { id: 'ss01', sample: '== === !==', acquisition: 'app-config', requiresCalt: true },
  { id: 'ss08', sample: '>>= -<<', acquisition: 'app-config' },
  { id: 'ss06', sample: 'all ill', acquisition: 'app-config', italicOnly: true, requiresCalt: true },
]

const WIDTH_SAMPLE_LINE =
  'export const render = (msg: string) => msg.trim().length > 0 ? msg : "ready => 0xA12";'

const PREVIEW_CJK_REGION: Record<Exclude<CjkLocale, 'none'>, 'CN' | 'TC' | 'JP' | 'KR'> = {
  cn: 'CN',
  tc: 'TC',
  jp: 'JP',
  kr: 'KR',
}

interface ChooseLivePreviewProps {
  mode: PreviewMode
  onSelectMode: (mode: PreviewMode) => void
  config: UnifiedFontConfig
  previewFontFamily: string
  featureSettings: string
  fontSizePx: number
  onFontSizeChange: (value: number) => void
  fontWeight: number
  onFontWeightChange: (value: number) => void
  compareDefault: boolean
  onCompareDefaultChange: (value: boolean) => void
  archiveName: string
  channel: 'stable' | 'beta'
  releaseTag: string
  sizeLabel: string | null
  formatLabel: string
  githubUrl: string
  downloadable: boolean
  showInlineDownload: boolean
}

function nfFileIcon(line: string): string {
  if (line.includes('.ts')) return '\ue628 '
  if (line.includes('.md')) return '\ue609 '
  return '\uf013 '
}

const DIFF_LINE_RE = /^(\s*\d+\s+)([+-])(\s.*)$/

function renderAgentLine(line: string): JSX.Element {
  if (!line) return <span class="block h-[0.9em]">{' '}</span>
  if (line.startsWith('╭') || line.startsWith('╰')) {
    return <span class="block text-[var(--border-strong)]">{line}</span>
  }
  if (line.startsWith('│')) {
    const inner = line.slice(1, -1)
    if (inner.includes('OpenAI Codex')) {
      return (
        <span class="block">
          <span class="text-[var(--border-strong)]">│</span>
          <span class="font-bold text-[var(--accent)]">{inner.slice(0, 4)}</span>
          <span class="font-semibold text-[var(--ink)]">{inner.slice(4)}</span>
          <span class="text-[var(--border-strong)]">│</span>
        </span>
      )
    }
    const colonIdx = inner.indexOf(':')
    if (colonIdx > 0 && (inner.startsWith(' model:') || inner.startsWith(' directory:'))) {
      const value = inner.slice(colonIdx + 1)
      const hintIdx = value.indexOf('/model')
      return (
        <span class="block">
          <span class="text-[var(--border-strong)]">│</span>
          <span class="text-[var(--subtle)]">{inner.slice(0, colonIdx + 1)}</span>
          <Show when={hintIdx >= 0} fallback={<span class="text-[var(--ink)]">{value}</span>}>
            <span class="text-[var(--ink)]">{value.slice(0, hintIdx)}</span>
            <span class="text-[var(--subtle)]">{value.slice(hintIdx)}</span>
          </Show>
          <span class="text-[var(--border-strong)]">│</span>
        </span>
      )
    }
    return (
      <span class="block">
        <span class="text-[var(--border-strong)]">│</span>
        <span class="text-[var(--muted)]">{inner}</span>
        <span class="text-[var(--border-strong)]">│</span>
      </span>
    )
  }
  if (line.startsWith('› ')) {
    return (
      <span class="block rounded-[3px] bg-[var(--bg)]/85 px-1.5 text-[var(--ink)]">
        <span class="font-bold text-[var(--accent)]">{'› '}</span>
        <span class="font-medium">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('  ') && !line.startsWith('  └ ') && !DIFF_LINE_RE.test(line)) {
    return <span class="block rounded-[3px] bg-[var(--bg)]/85 px-1.5 text-[var(--ink)]">{line}</span>
  }
  const diffMatch = DIFF_LINE_RE.exec(line)
  if (diffMatch) {
    const isAdd = diffMatch[2] === '+'
    return (
      <span
        class={[
          'block rounded-[2px] px-1',
          isAdd
            ? 'bg-[var(--sage-soft)]/65 text-[var(--syn-string)]'
            : 'bg-[var(--accent-soft)]/55 text-[var(--accent)]',
        ]}
      >
        <span class="text-[var(--subtle)]">{diffMatch[1]}</span>
        <span>{diffMatch[2]}</span>
        <span>{diffMatch[3]}</span>
      </span>
    )
  }
  if (line.startsWith('• ')) {
    const rest = line.slice(2)
    const firstWord = rest.split(' ')[0] ?? ''
    if (['Explored', 'Edited', 'Ran'].includes(firstWord)) {
      const tail = rest.slice(firstWord.length)
      return (
        <span class="block">
          <span class="text-[var(--syn-string)]">{'• '}</span>
          <span class="font-semibold text-[var(--ink)]">{firstWord}</span>
          <span class="text-[var(--muted)]">{tail}</span>
        </span>
      )
    }
    return (
      <span class="block">
        <span class="text-[var(--syn-func)]">{'• '}</span>
        <span class="text-[var(--ink)]">{rest}</span>
      </span>
    )
  }
  if (line.startsWith('  └ ')) {
    const body = line.slice(4)
    if (body.startsWith('✓ ')) {
      return (
        <span class="block">
          <span class="text-[var(--subtle)]">{'  └ '}</span>
          <span class="text-[var(--syn-string)]">{'✓ '}</span>
          <span class="text-[var(--ink)]">{body.slice(2)}</span>
        </span>
      )
    }
    return (
      <span class="block">
        <span class="text-[var(--subtle)]">{'  └ '}</span>
        <span class="text-[var(--muted)]">{body}</span>
      </span>
    )
  }
  if (line.startsWith('─ ')) {
    return <span class="block text-[var(--subtle)]">{line}</span>
  }
  return <span class="block text-[var(--ink)]">{line}</span>
}

function AgentLine(props: { line: string }): JSX.Element {
  const rendered = createMemo(() => renderAgentLine(props.line))
  return <>{rendered()}</>
}

function TerminalLine(props: { line: string; hasNerdFont: boolean }): JSX.Element {
  const rendered = createMemo(() => renderTerminalLine(props.line, props.hasNerdFont))
  return <>{rendered()}</>
}

function renderTerminalLine(line: string, hasNerdFont: boolean): JSX.Element {
  if (!line) return <span>{' '}</span>
  if (line.startsWith('subf in maple-font on ')) {
    const branch = line.slice('subf in maple-font on '.length)
    return (
      <span class="block">
        <span class="font-semibold text-[var(--syn-type)]">subf</span>
        <span class="text-[var(--muted)]"> in </span>
        <span class="font-semibold text-[var(--syn-func)]">
          {hasNerdFont ? '\uf07b maple-font' : 'maple-font'}
        </span>
        <span class="text-[var(--muted)]"> on </span>
        <span class="font-semibold text-[var(--syn-string)]">
          {hasNerdFont ? `\uea68 ${branch}` : branch}
        </span>
      </span>
    )
  }
  if (line.startsWith('❯ ')) {
    return (
      <span class="block">
        <span class="font-bold text-[var(--syn-string)]">{'❯ '}</span>
        <span class="font-medium text-[var(--ink)]">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('## ')) {
    return <span class="block text-[var(--syn-type)]">{line}</span>
  }
  if (line.startsWith('M  ') || line.startsWith('A  ') || line.startsWith('?? ')) {
    const prefix = line.slice(0, 3)
    const rest = line.slice(3)
    const color = line.startsWith('A  ')
      ? 'text-[var(--syn-string)]'
      : line.startsWith('?? ')
        ? 'text-[var(--accent)]'
        : 'text-[var(--syn-type)]'
    return (
      <span class={['block', color]}>
        {prefix}
        {hasNerdFont ? nfFileIcon(rest) : ''}
        <span class="text-[var(--ink)]">{rest}</span>
      </span>
    )
  }
  if (line.startsWith('✓ ')) {
    return (
      <span class="block">
        <span class="text-[var(--syn-string)]">{hasNerdFont ? '\uf00c ' : '✓ '}</span>
        <span class="text-[var(--ink)]">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('● ')) {
    return (
      <span class="block">
        <span class="text-[var(--syn-func)]">{'● '}</span>
        <span class="text-[var(--muted)]">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('dist/')) {
    const splitAt = line.indexOf('│')
    if (splitAt > 0) {
      return (
        <span class="block">
          <span class="text-[var(--syn-type)]">{line.slice(0, splitAt)}</span>
          <span class="text-[var(--subtle)]">│</span>
          <span class="text-[var(--muted)]">{line.slice(splitAt + 1)}</span>
        </span>
      )
    }
    return <span class="block text-[var(--syn-type)]">{line}</span>
  }
  if (line.startsWith(' ') && line.includes(' | ')) {
    const barIdx = line.indexOf(' | ')
    const stats = line.slice(barIdx + 3)
    const plusStart = stats.indexOf('+')
    const minusStart = stats.indexOf('-')
    const splitStat = plusStart >= 0 ? plusStart : minusStart
    return (
      <span class="block">
        <span class="text-[var(--ink)]">{line.slice(0, barIdx)}</span>
        <span class="text-[var(--subtle)]">{' | '}</span>
        <Show when={splitStat >= 0} fallback={<span class="text-[var(--muted)]">{stats}</span>}>
          <span class="text-[var(--muted)]">{stats.slice(0, splitStat)}</span>
          <span class="text-[var(--syn-string)]">{minusStart > splitStat ? stats.slice(splitStat, minusStart) : ''}</span>
          <span class="text-[var(--accent)]">{minusStart >= 0 ? stats.slice(minusStart) : ''}</span>
        </Show>
      </span>
    )
  }
  if (line.startsWith('exit ')) {
    return <span class="block font-medium text-[var(--syn-string)]">{line}</span>
  }
  return <span class="block text-[var(--muted)]">{line}</span>
}

function ChooseLivePreview(props: ChooseLivePreviewProps): JSX.Element {
  const { t } = useI18n()
  const sampleKey = () => props.config.selection.cjk
  const sample = createMemo(() => CHOOSE_PREVIEW_SAMPLES[sampleKey()])
  const agentLines = createMemo(() => sample().agent.split('\n'))
  const terminalLines = createMemo(() => sample().terminal.split('\n'))
  const hasNerdFont = () => props.config.selection.nerdFont !== 'none'
  const activeFontFamily = createMemo(() => {
    if (!props.compareDefault) return props.previewFontFamily
    const cfg = props.config
    const cjkPrefix =
      cfg.selection.cjk !== 'none'
        ? `${cjkFontFamily(PREVIEW_CJK_REGION[cfg.selection.cjk], 'default')}, `
        : ''
    const nfPrefix = cfg.selection.nerdFont !== 'none' ? '"Maple Preview NF", ' : ''
    return `${nfPrefix}${cjkPrefix}${widthFontFamily('default')}`
  })
  const activeFeatureSettings = () => (props.compareDefault ? '"calt" 1' : props.featureSettings)
  const previewTextStyle = createMemo<JSX.CSSProperties>(() => ({
    'font-family': activeFontFamily(),
    'font-feature-settings': activeFeatureSettings(),
    'font-size': `${props.fontSizePx}px`,
    'font-weight': String(props.fontWeight),
    'font-variation-settings': `"wght" ${props.fontWeight}`,
  }))

  return (
    <TabsRoot
      value={props.mode}
      onValueChange={(val) => props.onSelectMode(val as PreviewMode)}
      class="specimen-card flex min-h-0 h-full flex-col overflow-hidden"
    >
      <div class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-elevated)]/85 px-4 py-2.5">
        <div class="min-w-0 overflow-x-auto">
          <PillTabsList>
            <PillTab value="agent">{t('choose.previewAgent')}</PillTab>
            <PillTab value="markdown">{t('choose.previewCjk')}</PillTab>
            <PillTab value="code">{t('choose.previewCode')}</PillTab>
            <PillTab value="terminal">{t('choose.previewTerminal')}</PillTab>
          </PillTabsList>
        </div>
        <div class="flex shrink-0 items-center gap-2 font-mono text-[11px] text-[var(--muted)]">
          <span>{t('choose.compareDefault')}</span>
          <Switch
            checked={props.compareDefault}
            onCheckedChange={props.onCompareDefaultChange}
            ariaLabel={t('choose.compareDefault')}
          />
        </div>
      </div>

      {/* Preview typography controls: size & weight sliders */}
      <div class="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-1.5 border-b border-[var(--border)] bg-[var(--surface)]/75 px-4 py-1.5 font-mono text-[11px] text-[var(--muted)]">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-1">
          <div class="flex items-center gap-2">
            <span class="shrink-0">{t('specimen.size')}</span>
            <Slider
              min={11}
              max={20}
              step={1}
              value={props.fontSizePx}
              onValueChange={props.onFontSizeChange}
              ariaLabel={t('specimen.size')}
              class="w-20"
            />
            <span class="w-8 shrink-0 font-semibold tabular-nums text-[var(--ink)]">
              {props.fontSizePx}px
            </span>
          </div>
          <div class="flex items-center gap-2">
            <span class="shrink-0">{t('specimen.weight')}</span>
            <Slider
              min={100}
              max={800}
              step={50}
              value={props.fontWeight}
              onValueChange={props.onFontWeightChange}
              ariaLabel={t('specimen.weight')}
              class="w-20"
            />
            <span class="w-7 shrink-0 font-semibold tabular-nums text-[var(--ink)]">
              {props.fontWeight}
            </span>
          </div>
        </div>
        <Show when={props.compareDefault}>
          <span class="rounded-full bg-[var(--sage-soft)] px-2 py-0.5 text-[10px] font-semibold text-[var(--sage)]">
            {t('choose.comparingDefaultBadge')}
          </span>
        </Show>
      </div>

      <div
        class="flex min-h-[320px] flex-1 flex-col overflow-hidden leading-[1.6] text-[var(--ink)] lg:min-h-0"
        style={previewTextStyle()}
      >
        <TabsPanel value="agent" class="flex min-h-0 flex-1 flex-col [[hidden]]:hidden">
          <div class="min-h-0 flex-1 overflow-auto px-5 pt-4 pb-3 sm:px-6 sm:pt-5">
            <pre
              class="m-0 overflow-x-auto whitespace-pre font-mono leading-[1.58]"
              style={previewTextStyle()}
            >
              <For each={agentLines()} keyed={false}>
                {(line) => <AgentLine line={line()} />}
              </For>
            </pre>
          </div>
          <div class="shrink-0 border-t border-[var(--border)] bg-[var(--surface-elevated)]/65 px-4 pt-3 pb-2.5 sm:px-5">
            <div class="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-[12.5px]">
              <div class="flex min-w-0 items-center gap-2">
                <span class="shrink-0 font-bold text-[var(--accent)]">›</span>
                <span class="truncate text-[var(--subtle)]">{sample().agentPromptPlaceholder}</span>
              </div>
              <span class="shrink-0 rounded-[4px] border border-[var(--border)] px-1.5 py-0.5 text-[10px] text-[var(--subtle)]">
                ↵
              </span>
            </div>
            <p class="m-0 mt-1.5 truncate px-1 text-[11px] text-[var(--subtle)]">
              {sample().agentStatusHint}
            </p>
          </div>
        </TabsPanel>
        <TabsPanel value="markdown" class="min-h-0 flex-1 overflow-auto p-5 sm:p-6 [[hidden]]:hidden">
          <CodeHighlight
            code={sample().markdown}
            lang="markdown"
            class="leading-[1.6]"
            style={previewTextStyle()}
          />
          <Show when={props.config.selection.cjk === 'none'}>
            <p class="mt-3 font-mono text-[11px] text-[var(--subtle)]">
              {t('choose.cjkOffPreviewNote')}
            </p>
          </Show>
        </TabsPanel>
        <TabsPanel value="code" class="min-h-0 flex-1 overflow-auto p-5 sm:p-6 [[hidden]]:hidden">
          <CodeHighlight
            code={sample().code}
            showLineNumbers
            class="leading-[1.6]"
            style={previewTextStyle()}
          />
        </TabsPanel>
        <TabsPanel value="terminal" class="min-h-0 flex-1 overflow-auto p-5 sm:p-6 [[hidden]]:hidden">
          <pre
            class="m-0 overflow-x-auto whitespace-pre font-mono leading-[1.6]"
            style={previewTextStyle()}
          >
            <For each={terminalLines()} keyed={false}>
              {(line) => <TerminalLine line={line()} hasNerdFont={hasNerdFont()} />}
            </For>
          </pre>
        </TabsPanel>
      </div>

      {/* Dynamic matched archive bar */}
      <Show when={props.downloadable}>
        <div class="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] bg-[var(--bg)]/70 px-4 py-3 sm:px-5">
          <div class="min-w-0 space-y-0.5">
            <div class="flex items-center gap-2">
              <span class="truncate font-mono text-[12px] font-semibold text-[var(--ink)]">
                {props.archiveName}
              </span>
              <span
                class={[
                  'shrink-0 rounded-full px-2 py-0.5 font-mono text-[10px] font-medium uppercase tracking-[0.04em]',
                  props.channel === 'beta'
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                    : 'bg-[var(--sage-soft)] text-[var(--sage)]',
                ]}
              >
                {props.channel === 'beta' ? t('choose.beta') : t('choose.stable')}
              </span>
            </div>
            <p class="font-mono text-[11px] text-[var(--subtle)]">
              {props.releaseTag}
              {props.sizeLabel ? ` · ${props.sizeLabel}` : ''}
              {' · '}
              {props.formatLabel}
            </p>
          </div>
          <Show when={props.showInlineDownload}>
            <a
              href={props.githubUrl}
              target="_blank"
              rel="noreferrer"
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-3 font-mono text-[11.5px] font-medium text-[var(--ink)] transition-colors hover:(border-[var(--accent)] text-[var(--accent)])"
            >
              <span class="i-lucide-download text-[13px]" />
              <span>{t('choose.downloadZip')}</span>
            </a>
          </Show>
        </div>
      </Show>
    </TabsRoot>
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
  const [previewFontSize, setPreviewFontSize] = createSignal(13)
  const [previewWeight, setPreviewWeight] = createSignal(400)
  const [compareDefault, setCompareDefault] = createSignal(false)
  const [mobilePreviewOpen, setMobilePreviewOpen] = createSignal(false)
  const [getTab, setGetTab] = createSignal<GetTab>('download')
  const [copiedKey, setCopiedKey] = createSignal<string | null>(null)
  const [widthMeasurePx, setWidthMeasurePx] = createSignal(420)
  const [widthBoxEl, setWidthBoxEl] = createSignal<HTMLDivElement | undefined>()
  let stepBody: HTMLDivElement | undefined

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
        ? `${cjkFontFamily(PREVIEW_CJK_REGION[cfg.selection.cjk], cfg.selection.width)}, `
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
      const normalized = normalizeArchiveSelection({
        width: nextSel.width,
        format: prev.build.format,
        hinted: prev.build.hinted,
        cjk: nextSel.cjk,
        nerdFont: nextSel.nerdFont,
      })
      return {
        ...prev,
        selection: {
          ...nextSel,
          nerdFont: normalized.nerdFont,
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
      const normalized = normalizeArchiveSelection({
        width: prev.selection.width,
        format: nextBuild.format,
        hinted: nextBuild.hinted,
        cjk: prev.selection.cjk,
        nerdFont: prev.selection.nerdFont,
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

  const toggleExtraFeature = (id: string) => {
    editConfig((prev) => {
      const set = new Set(prev.extraFeatures)
      if (set.has(id)) set.delete(id)
      else set.add(id)
      return { ...prev, extraFeatures: Array.from(set).sort() }
    })
  }

  const copyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedKey(key)
      window.setTimeout(() => {
        setCopiedKey((curr) => (curr === key ? null : curr))
      }, 1600)
    } catch {
      // Ignore clipboard failures.
    }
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
      case 'style':
        return t('choose.stepStyle')
      case 'width':
        return t('choose.stepWidth')
      case 'language':
        return t('choose.stepLanguage')
      case 'icons':
        return t('choose.stepIcons')
      case 'details':
        return t('choose.stepDetails')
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
    <section class="lg:playground-shell-h flex w-full flex-col px-5 py-4 sm:px-6 lg:overflow-hidden lg:px-7">
      <Stepper.Root
        value={step()}
        onValueChange={(value) => {
          const next = String(value) as ChooseStepId
          if (STEPS.includes(next)) {
            goToStep(next)
          }
        }}
        class="flex min-h-0 w-full flex-1 flex-col gap-4"
      >
        {/* Stepper bar */}
        <div class="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-[var(--border)] pb-3">
          <Stepper.List
            aria-label={t('choose.stepsAria')}
            class="flex items-center gap-1 overflow-x-auto pb-0.5"
          >
            <For each={STEPS}>
              {(id, idx) => (
                <Stepper.Item value={id} class="group flex shrink-0 items-center">
                  <Stepper.Trigger class="flex shrink-0 cursor-pointer items-center gap-2 rounded-full px-2 py-1 font-mono text-[11.5px] text-[var(--muted)] outline-none transition-colors hover:text-[var(--ink)] focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2) data-[active]:(font-semibold text-[var(--ink)]) data-[status=completed]:text-[var(--ink)]">
                    <Stepper.Indicator class="flex size-5 shrink-0 items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--bg)] font-mono text-[10px] font-medium tabular-nums text-[var(--muted)] transition-colors duration-200 group-data-[active]:(border-[var(--cta-bg)] bg-[var(--cta-bg)] text-[var(--cta-ink)]) group-data-[status=completed]:(border-[var(--accent)]/50 bg-[var(--accent-soft)] text-[var(--accent)])">
                      {idx() < stepIndex() ? (
                        <span class="i-lucide-check text-[11px]" />
                      ) : (
                        idx()
                      )}
                    </Stepper.Indicator>
                    <Stepper.Title class="whitespace-nowrap">{stepLabel(id)}</Stepper.Title>
                  </Stepper.Trigger>
                  <Show when={idx() < STEPS.length - 1}>
                    <Stepper.Separator class="mx-1 h-[1px] w-4 shrink-0 bg-[var(--border)] transition-colors duration-250 data-[status=completed]:bg-[var(--accent)]/60 sm:w-5" />
                  </Show>
                </Stepper.Item>
              )}
            </For>
          </Stepper.List>

          <div class="flex items-center gap-3 font-mono text-[11.5px]">
            <button
              type="button"
              onClick={resetConfig}
              class="min-h-8 cursor-pointer text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
            >
              {t('choose.restart')}
            </button>
            <button
              type="button"
              onClick={handleShare}
              class="inline-flex min-h-8 cursor-pointer items-center gap-1 text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
            >
              <span
                class={copiedKey() === 'share' ? 'i-lucide-check text-[var(--sage)]' : 'i-lucide-link'}
              />
              <span>{copiedKey() === 'share' ? t('playground.sharedBtn') : t('playground.shareBtn')}</span>
            </button>
          </div>
        </div>

        {/* Mobile collapsible preview */}
        <div class="lg:hidden">
          <button
            type="button"
            aria-expanded={mobilePreviewOpen() ? 'true' : 'false'}
            onClick={() => setMobilePreviewOpen((v) => !v)}
            class="flex w-full cursor-pointer items-center justify-between rounded-md border border-[var(--border)] bg-[var(--surface)] px-4 py-3 font-mono text-[12px] text-[var(--ink)]"
          >
            <span class="truncate font-semibold">
              {t('choose.preview')} · {exactFamily()}
            </span>
            <span
              class={['i-lucide-chevron-down shrink-0 transition-transform', { 'rotate-180': mobilePreviewOpen() }]}
            />
          </button>
          <Show when={mobilePreviewOpen()}>
            <div class="mt-3">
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
          </Show>
        </div>

        {/* Main 2-column desktop split */}
        <div class="grid min-h-0 flex-1 grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1.08fr)_minmax(0,0.92fr)] lg:items-stretch lg:gap-8 lg:overflow-hidden">
          {/* Left: conversational step panel */}
          <div class="flex min-w-0 flex-col lg:min-h-0 lg:overflow-hidden">
            <div class="min-h-0 flex-1 lg:overflow-y-auto lg:pr-2"><div ref={stepBody} class="flow-root">
            {/* Step 0: Welcome */}
            <Stepper.Content value="welcome" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-3">
                  <p class="section-eyebrow">
                    <span class="size-1.5 rounded-full bg-[var(--accent)]" />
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
                            ? 'border-[var(--accent)]/45 bg-[var(--surface-elevated)]'
                            : 'border-[var(--border)] bg-[var(--surface)]/90',
                        ]}
                      >
                        <div class="min-w-0 space-y-1.5">
                          <div class="flex flex-wrap items-center gap-2">
                            <h2 class="m-0 font-mono text-[17.5px] font-bold tracking-[-0.02em] text-[var(--ink)]">
                              {card.family}
                            </h2>
                            <span
                              class={[
                                'rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.06em]',
                                card.primary
                                  ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                                  : 'bg-[var(--sage-soft)] text-[var(--sage)]',
                              ]}
                            >
                              {card.badge}
                            </span>
                          </div>
                          <p class="m-0 font-mono text-[12px] font-light leading-[1.55] text-[var(--muted)]">
                            {card.reason}
                          </p>
                          <p class="m-0 truncate font-mono text-[11px] tabular-nums text-[var(--subtle)]">
                            {card.plan.prebuilt.archiveName} · {card.plan.prebuilt.releaseTag}
                            {card.sizeLabel ? ` · ${card.sizeLabel}` : ''}
                          </p>
                        </div>

                        <a
                          href={card.plan.prebuilt.githubUrl}
                          target="_blank"
                          rel="noreferrer"
                          class={[
                            card.primary ? 'pill-primary' : 'pill-sage',
                            'h-9 w-full shrink-0 justify-center px-4 text-[12px] sm:w-auto',
                          ]}
                        >
                          <span class="i-lucide-download text-[13.5px]" />
                          <span>{t('choose.downloadZip')}</span>
                        </a>
                      </div>
                    )}
                  </For>

                  <div class="specimen-card flex flex-col gap-3.5 border-[var(--border)] bg-[var(--surface)]/90 p-4.5 sm:flex-row sm:items-center sm:justify-between sm:gap-5">
                    <div class="min-w-0 space-y-2">
                      <div class="flex items-center gap-2.5">
                        <span class="inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-[var(--surface-elevated)] text-[var(--ink)] ring-1 ring-[var(--border)]">
                          <span class="i-lucide-sliders-horizontal text-[14px]" />
                        </span>
                        <h2 class="m-0 font-mono text-[17.5px] font-bold tracking-[-0.02em] text-[var(--ink)]">
                          {t('choose.configureBtn')}
                        </h2>
                      </div>
                      <div class="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11.5px] text-[var(--muted)]">
                        <For each={['style', 'width', 'language', 'icons', 'details'] as const}>
                          {(id, index) => (
                            <span class="inline-flex items-center gap-1">
                              <span class="tabular-nums text-[10px] text-[var(--subtle)]">
                                {String(index() + 1).padStart(2, '0')}
                              </span>
                              <span>{stepLabel(id)}</span>
                            </span>
                          )}
                        </For>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => goToStep('style')}
                      class="pill-secondary h-9 w-full shrink-0 cursor-pointer justify-center px-4 text-[12px] sm:w-auto"
                    >
                      <span>{t('choose.nextBtn')}</span>
                      <span class="i-lucide-arrow-right text-[13.5px]" />
                    </button>
                  </div>
                </div>

                <div class="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 font-mono text-[12.5px] text-[var(--muted)]">
                  <a
                    href={playgroundHref()}
                    class="inline-flex items-center gap-1.5 underline decoration-[var(--border-strong)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
                  >
                    <span class="i-lucide-sliders-horizontal text-[13px]" />
                    <span>{t('choose.advancedPlayground')}</span>
                  </a>
                  <a
                    href={REPO_RELEASES_URL}
                    target="_blank"
                    rel="noreferrer"
                    class="inline-flex items-center gap-1.5 underline decoration-[var(--border-strong)] underline-offset-4 transition-colors hover:(text-[var(--ink)] decoration-[var(--accent)])"
                  >
                    <svg aria-hidden="true" viewBox="0 0 24 24" class="size-3.5 shrink-0 fill-current">
                      <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
                    </svg>
                    <span>{t('choose.allReleases')}</span>
                    <span class="i-lucide-arrow-up-right text-[13px]" />
                  </a>
                </div>
              </div>
            </Stepper.Content>

            {/* Step 1: Style */}
            <Stepper.Content value="style" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-2">
                  <h2 class="section-title mt-0">{t('choose.styleQuestion')}</h2>
                  <p class="text-[14px] font-light leading-[1.7] text-[var(--muted)]">
                    {t('choose.styleHelp')}
                  </p>
                </div>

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
                        <button
                          type="button"
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => updateSelection({ style: opt.id })}
                          class={[
                            'flex cursor-pointer flex-col gap-3 rounded-md border p-5 text-left transition-colors',
                            active()
                              ? 'border-[var(--accent)] bg-[var(--accent-soft)]/55'
                              : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]',
                          ]}
                        >
                          <div class="flex items-center justify-between gap-2">
                            <span class="font-mono text-[16px] font-bold text-[var(--ink)]">
                              {opt.title}
                            </span>
                            <span
                              class={[
                                'size-4 rounded-full border',
                                active()
                                  ? 'border-[var(--accent)] bg-[var(--accent)]'
                                  : 'border-[var(--border-strong)]',
                              ]}
                            />
                          </div>
                          <div
                            class="space-y-1 rounded-sm bg-[var(--bg)]/80 p-3 font-mono text-[17px] leading-[1.4] text-[var(--ink)]"
                            style={{ 'font-feature-settings': opt.settings }}
                          >
                            <div>@ $ &amp; % Q 0 7</div>
                            <div class="italic text-[var(--accent)]">a g i l r f</div>
                          </div>
                          <p class="font-mono text-[12px] font-light leading-[1.6] text-[var(--muted)]">
                            {opt.desc}
                          </p>
                        </button>
                      )
                    }}
                  </For>
                </div>

                <p class="rounded-md border border-[var(--border)] bg-[var(--surface)]/70 px-4 py-3 font-mono text-[12px] text-[var(--muted)]">
                  {t('choose.normalVsRegularNote')}
                </p>

                {/* Static (recommended) vs Variable font selector */}
                <div class="space-y-2.5">
                  <p class="m-0 font-mono text-[12px] font-semibold text-[var(--ink)]">
                    {t('choose.fontTypeLabel')}
                  </p>
                  <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <For
                      each={
                        [
                          {
                            id: 'static' as const,
                            title: t('choose.staticOption'),
                            desc: t('choose.staticOptionDesc'),
                            recommended: true,
                          },
                          {
                            id: 'variable' as const,
                            title: t('choose.variableOption'),
                            desc: t('choose.variableOptionDesc'),
                            recommended: false,
                          },
                        ] as const
                      }
                    >
                      {(opt) => {
                        const isVar = opt.id === 'variable'
                        const disabled = () =>
                          isVar &&
                          !isFormatAllowed(
                            'variable',
                            config().selection.cjk,
                            config().selection.nerdFont,
                            config().selection.width,
                          )
                        const active = () =>
                          isVar
                            ? config().build.format === 'variable'
                            : config().build.format !== 'variable'
                        return (
                          <button
                            type="button"
                            disabled={disabled()}
                            aria-pressed={active() ? 'true' : 'false'}
                            onClick={() => {
                              if (!disabled()) {
                                updateBuild({
                                  format: isVar ? 'variable' : 'ttf',
                                  hinted: false,
                                })
                              }
                            }}
                            class={[
                              'flex flex-col gap-1.5 rounded-md border px-4 py-3 text-left transition-colors',
                              disabled()
                                ? 'cursor-not-allowed border-dashed border-[var(--border)] bg-[var(--surface)]/45 opacity-55'
                                : active()
                                  ? 'cursor-pointer border-[var(--accent)] bg-[var(--accent-soft)]/55'
                                  : 'cursor-pointer border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]',
                            ]}
                          >
                            <div class="flex items-center justify-between gap-2">
                              <div class="flex items-center gap-2">
                                <span class="font-mono text-[13.5px] font-bold text-[var(--ink)]">
                                  {opt.title}
                                </span>
                                <Show when={opt.recommended}>
                                  <span class="rounded-full bg-[var(--sage-soft)] px-2 py-0.5 font-mono text-[9.5px] font-semibold uppercase text-[var(--sage)]">
                                    {t('choose.recommendedBadge')}
                                  </span>
                                </Show>
                              </div>
                              <span
                                class={[
                                  'size-3.5 rounded-full border',
                                  active()
                                    ? 'border-[var(--accent)] bg-[var(--accent)]'
                                    : 'border-[var(--border-strong)]',
                                ]}
                              />
                            </div>
                            <span class="font-mono text-[11.5px] font-light text-[var(--muted)]">
                              {opt.desc}
                            </span>
                          </button>
                        )
                      }}
                    </For>
                  </div>
                  <Show
                    when={
                      !isFormatAllowed(
                        'variable',
                        config().selection.cjk,
                        config().selection.nerdFont,
                        config().selection.width,
                      )
                    }
                  >
                    <p class="m-0 rounded-md border border-[var(--border)] bg-[var(--surface)]/70 px-3.5 py-2.5 font-mono text-[11.5px] leading-[1.55] text-[var(--muted)]">
                      {t('choose.compactWidthNoVariableNote')}
                    </p>
                  </Show>
                </div>
              </div>
            </Stepper.Content>

            {/* Step 2: Width */}
            <Stepper.Content value="width" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-2">
                  <h2 class="section-title mt-0">{t('choose.widthQuestion')}</h2>
                  <p class="text-[14px] font-light leading-[1.7] text-[var(--muted)]">
                    {t('choose.widthHelp')}
                  </p>
                </div>

                <div
                  ref={setWidthBoxEl}
                  class="divide-y divide-[var(--border)] border-y border-[var(--border)]"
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
                            'relative flex w-full cursor-pointer flex-col gap-2 py-4 pl-4 pr-2 text-left transition-colors sm:py-5 sm:pl-5',
                            active()
                              ? 'bg-[var(--accent-soft)]/45'
                              : 'bg-transparent hover:bg-[var(--surface)]/65',
                          ]}
                        >
                          <span
                            aria-hidden="true"
                            class={[
                              'absolute inset-y-0 left-0 w-[3px] transition-colors',
                              active() ? 'bg-[var(--accent)]' : 'bg-transparent',
                            ]}
                          />
                          <div class="flex flex-wrap items-baseline justify-between gap-2">
                            <div class="flex items-baseline gap-2.5">
                              <span
                                class={[
                                  'font-mono text-[15px] font-bold',
                                  active() ? 'text-[var(--accent)]' : 'text-[var(--ink)]',
                                ]}
                              >
                                {label()}
                              </span>
                              <span class="font-mono text-[11.5px] text-[var(--subtle)]">
                                {desc()}
                              </span>
                            </div>
                            <span class="font-mono text-[11.5px] font-semibold tabular-nums text-[var(--accent)]">
                              ~{calcCols(item.emRatio)} cols
                            </span>
                          </div>
                          <div
                            class="w-full overflow-hidden whitespace-nowrap font-mono text-[13.5px] leading-[1.6] text-[var(--ink)]"
                            style={{ 'font-family': widthFontFamily(item.id) }}
                          >
                            {WIDTH_SAMPLE_LINE}
                          </div>
                        </button>
                      )
                    }}
                  </For>
                </div>

                <Show when={config().selection.width !== 'default'}>
                  <p class="m-0 rounded-md border border-[var(--accent)]/35 bg-[var(--accent-soft)]/45 px-4 py-3 font-mono text-[12px] leading-[1.6] text-[var(--ink)]">
                    {t('choose.compactWidthLimitsNote')}
                  </p>
                </Show>
              </div>
            </Stepper.Content>

            {/* Step 3: Languages */}
            <Stepper.Content value="language" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-2">
                  <h2 class="section-title mt-0">{t('choose.langQuestion')}</h2>
                  <p class="text-[14px] font-light leading-[1.7] text-[var(--muted)]">
                    {t('choose.langHelp')}
                  </p>
                </div>

                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <For each={LANGUAGE_ITEMS}>
                    {(item) => {
                      const active = () => config().selection.cjk === item.id
                      const font = () =>
                        item.id === 'none'
                          ? widthFontFamily(config().selection.width)
                          : `${cjkFontFamily(PREVIEW_CJK_REGION[item.id], config().selection.width)}, ${widthFontFamily(config().selection.width)}`
                      return (
                        <button
                          type="button"
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => updateSelection({ cjk: item.id })}
                          class={[
                            'flex cursor-pointer flex-col gap-2 rounded-md border p-4 text-left transition-colors',
                            active()
                              ? 'border-[var(--accent)] bg-[var(--accent-soft)]/55'
                              : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]',
                          ]}
                        >
                          <div class="flex items-center justify-between gap-2">
                            <span class="font-mono text-[14px] font-bold text-[var(--ink)]">
                              {item.id === 'none' ? t('choose.latinOnly') : item.label}
                            </span>
                            <span class="font-mono text-[10.5px] font-semibold text-[var(--subtle)]">
                              {item.code}
                            </span>
                          </div>
                          <span
                            class="font-mono text-[13.5px] text-[var(--muted)]"
                            style={{ 'font-family': font() }}
                          >
                            {item.sample}
                          </span>
                        </button>
                      )
                    }}
                  </For>
                </div>

                <Show when={config().selection.cjk !== 'none'}>
                  <p class="rounded-md border border-[var(--sage)]/40 bg-[var(--sage-soft)]/50 px-4 py-3 font-mono text-[12px] text-[var(--ink)]">
                    {config().selection.width === 'default'
                      ? t('choose.cjkNoteDefaultWidth')
                      : t('choose.cjkNoteCompactWidth')}
                  </p>
                </Show>
              </div>
            </Stepper.Content>

            {/* Step 4: Icons */}
            <Stepper.Content value="icons" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-2">
                  <h2 class="section-title mt-0">{t('choose.iconsQuestion')}</h2>
                  <p class="text-[14px] font-light leading-[1.7] text-[var(--muted)]">
                    {t('choose.iconsHelp')}
                  </p>
                </div>

                <Show when={config().selection.cjk !== 'none' && config().selection.nerdFont !== 'none'}>
                  <div class="rounded-md border border-[var(--sage)]/45 bg-[var(--sage-soft)]/55 px-4 py-3 font-mono text-[12px] text-[var(--ink)]">
                    {t('choose.cjkIncludesNfNote')}
                  </div>
                </Show>

                <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <button
                    type="button"
                    disabled={config().selection.cjk !== 'none'}
                    aria-pressed={config().selection.nerdFont === 'none' ? 'true' : 'false'}
                    onClick={() => {
                      if (config().selection.cjk === 'none') updateSelection({ nerdFont: 'none' })
                    }}
                    class={[
                      'flex flex-col gap-3 rounded-md border p-5 text-left transition-colors disabled:(cursor-not-allowed opacity-45)',
                      config().selection.cjk === 'none' ? 'cursor-pointer' : '',
                      config().selection.nerdFont === 'none'
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)]/55'
                        : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]',
                    ]}
                  >
                    <span class="font-mono text-[15px] font-bold text-[var(--ink)]">
                      {t('choose.iconsOffTitle')}
                    </span>
                    <div class="rounded-sm bg-[var(--bg)]/80 px-3 py-2.5 font-mono text-[12.5px] text-[var(--ink)]">
                      maple-font / main / index.ts
                    </div>
                    <p class="font-mono text-[12px] font-light text-[var(--muted)]">
                      {t('choose.iconsOffDesc')}
                    </p>
                  </button>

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
                        ? 'border-[var(--accent)] bg-[var(--accent-soft)]/55'
                        : 'border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]',
                    ]}
                  >
                    <span class="font-mono text-[15px] font-bold text-[var(--ink)]">
                      {t('choose.iconsOnTitle')}
                    </span>
                    <div
                      class="rounded-sm bg-[var(--bg)]/80 px-3 py-2.5 font-mono text-[12.5px] text-[var(--ink)]"
                      style={{ 'font-family': '"Maple Preview NF", "Maple Mono VF", monospace' }}
                    >
                      {'\uf07b maple-font  \uea68 main  \ueae9 index.ts'}
                    </div>
                    <p class="font-mono text-[12px] font-light text-[var(--muted)]">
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
                  <div class="space-y-2.5">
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
                          return (
                            <button
                              type="button"
                              disabled={disabled()}
                              aria-pressed={config().selection.nerdFont === v.id ? 'true' : 'false'}
                              onClick={() => {
                                if (!disabled()) updateSelection({ nerdFont: v.id })
                              }}
                              class={[
                                'rounded-full border px-3 py-1.5 font-mono text-[11.5px] transition-colors',
                                disabled()
                                  ? 'cursor-not-allowed border-dashed border-[var(--border)] bg-[var(--surface)]/45 text-[var(--subtle)] opacity-55'
                                  : config().selection.nerdFont === v.id
                                    ? 'cursor-pointer border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                                    : 'cursor-pointer border-[var(--border)] bg-[var(--surface)] text-[var(--muted)] hover:text-[var(--ink)]',
                              ]}
                            >
                              {v.label}
                            </button>
                          )
                        }}
                      </For>
                    </div>
                    <Show when={config().selection.width !== 'default'}>
                      <p class="m-0 font-mono text-[11.5px] text-[var(--muted)]">
                        {t('choose.compactWidthNoNfVariantNote')}
                      </p>
                    </Show>
                  </div>
                </Show>
              </div>
            </Stepper.Content>

            {/* Step 5: Details */}
            <Stepper.Content value="details" data-dir={direction()} class="choose-step-panel outline-none">
              <div class="space-y-6">
                <div class="space-y-2">
                  <h2 class="section-title mt-0">{t('choose.detailsQuestion')}</h2>
                  <p class="text-[14px] font-light leading-[1.7] text-[var(--muted)]">
                    {t('choose.detailsHelp')}
                  </p>
                </div>

                <div class="flex flex-wrap items-center justify-between gap-4 rounded-md border border-[var(--border)] bg-[var(--surface)] px-5 py-4">
                  <div class="min-w-0 flex-1 space-y-2">
                    <div class="flex items-baseline gap-2">
                      <span class="font-mono text-[14px] font-bold text-[var(--ink)]">
                        {t('choose.ligaturesLabel')}
                      </span>
                      <span class="font-mono text-[10.5px] text-[var(--subtle)]">calt</span>
                    </div>
                    <div class="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[14px]">
                      <span
                        class={[
                          'transition-colors',
                          !config().selection.ligature
                            ? 'font-semibold text-[var(--ink)]'
                            : 'text-[var(--subtle)]',
                        ]}
                        style={{
                          'font-feature-settings': '"calt" 0',
                          'font-variant-ligatures': 'none',
                        }}
                      >
                        {'=> -> !== ==='}
                      </span>
                      <span aria-hidden="true" class="text-[11px] text-[var(--subtle)]">
                        /
                      </span>
                      <span
                        class={[
                          'transition-colors',
                          config().selection.ligature
                            ? 'font-semibold text-[var(--accent)]'
                            : 'text-[var(--subtle)]',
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

                <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <For each={DETAIL_TOGGLES}>
                    {(feat) => {
                      const caltOn = () => config().selection.ligature
                      const demoted = () => Boolean(feat.requiresCalt && !caltOn())
                      const active = () => !demoted() && effectiveFeatures().has(feat.id)
                      const caltFlag = () => (caltOn() ? 1 : 0)
                      return (
                        <button
                          type="button"
                          disabled={demoted()}
                          aria-pressed={active() ? 'true' : 'false'}
                          onClick={() => {
                            if (!demoted()) toggleExtraFeature(feat.id)
                          }}
                          class={[
                            'flex flex-col gap-2 rounded-md border p-3.5 text-left transition-colors',
                            demoted()
                              ? 'cursor-not-allowed border-dashed border-[var(--border)] bg-[var(--surface)]/45 opacity-55'
                              : active()
                                ? 'cursor-pointer border-[var(--accent)]/70 bg-[var(--accent-soft)]/50'
                                : 'cursor-pointer border-[var(--border)] bg-[var(--surface)] hover:border-[var(--border-strong)]',
                          ]}
                        >
                          <div class="flex items-center justify-between gap-2">
                            <span class="truncate font-mono text-[12px] font-semibold text-[var(--ink)]">
                              {t(`choose.feat_${feat.id}` as 'choose.feat_zero')}
                            </span>
                            <div class="flex shrink-0 items-center gap-1.5">
                              <Show when={demoted()}>
                                <span class="font-mono text-[10px] text-[var(--subtle)]">
                                  {t('choose.requiresLigatures')}
                                </span>
                              </Show>
                              <span class="font-mono text-[10px] text-[var(--subtle)]">
                                {feat.id}
                              </span>
                            </div>
                          </div>
                          <div class="flex items-baseline justify-between gap-2 font-mono text-[14.5px]">
                            <span
                              class={[
                                'min-w-0 truncate transition-colors',
                                { italic: Boolean(feat.italicOnly) },
                                !active() && !demoted()
                                  ? 'text-[var(--ink)]'
                                  : 'text-[var(--subtle)]',
                              ]}
                              style={{
                                'font-feature-settings': `"calt" ${caltFlag()}, "${feat.id}" 0`,
                                'font-variant-ligatures': caltOn() ? 'contextual' : 'none',
                              }}
                            >
                              {feat.sample}
                            </span>
                            <span aria-hidden="true" class="shrink-0 text-[11px] text-[var(--subtle)]">
                              →
                            </span>
                            <span
                              class={[
                                'min-w-0 truncate transition-colors',
                                { italic: Boolean(feat.italicOnly) },
                                active()
                                  ? 'font-semibold text-[var(--accent)]'
                                  : 'text-[var(--muted)]',
                              ]}
                              style={{
                                'font-feature-settings': `"calt" ${caltFlag()}, "${feat.id}" 1`,
                                'font-variant-ligatures': caltOn() ? 'contextual' : 'none',
                              }}
                            >
                              {feat.sample}
                            </span>
                          </div>
                        </button>
                      )
                    }}
                  </For>
                </div>

                <a
                  href={playgroundHref()}
                  class="inline-flex items-center gap-1.5 font-mono text-[12.5px] font-medium text-[var(--accent)] underline decoration-[var(--accent)]/40 underline-offset-4 hover:decoration-[var(--accent)]"
                >
                  <span>{t('choose.customizeAllFeatures')}</span>
                  <span class="i-lucide-arrow-right text-[13px]" />
                </a>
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
                        <h2 class="m-0 font-mono text-[clamp(1.3rem,2.4vw,1.7rem)] font-bold tracking-[-0.025em] text-[var(--ink)]">
                          {exactFamily()}
                        </h2>
                        <span
                          class={[
                            'rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold uppercase',
                            plan().prebuilt.channel === 'beta'
                              ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                              : 'bg-[var(--sage-soft)] text-[var(--sage)]',
                          ]}
                        >
                          {plan().prebuilt.channel === 'beta' ? t('choose.beta') : t('choose.stable')}
                        </span>
                      </div>
                      <p class="m-0 truncate font-mono text-[11.5px] tabular-nums text-[var(--subtle)]">
                        {downloadable() ? `${plan().prebuilt.archiveName} · ` : ''}{plan().prebuilt.releaseTag}
                        {downloadable() && sizeLabel() ? ` · ${sizeLabel()}` : ''}
                      </p>
                    </div>

                    <a
                      href={downloadable() ? plan().prebuilt.githubUrl : playgroundHref()}
                      target={downloadable() ? '_blank' : undefined}
                      rel="noreferrer"
                      class="pill-primary h-9 shrink-0 justify-center px-4 text-[12px]"
                    >
                      <span class={downloadable() ? 'i-lucide-download text-[14px]' : 'i-lucide-sliders-horizontal text-[14px]'} />
                      <span>{downloadable() ? t('choose.downloadNow') : t('choose.openInPlayground')}</span>
                    </a>
                  </div>

                  {/* Clean key-value spec grid */}
                  <dl class="m-0 grid grid-cols-2 gap-x-5 gap-y-2 border-t border-[var(--border)] pt-3.5 font-mono text-[11.5px] sm:grid-cols-3">
                    <div class="space-y-0.5">
                      <dt class="text-[10.5px] text-[var(--subtle)]">{t('choose.stepStyle')}</dt>
                      <dd class="m-0 font-medium text-[var(--ink)]">
                        {config().selection.style === 'normal' ? t('choose.normalStyle') : t('choose.defaultStyle')}
                      </dd>
                    </div>
                    <div class="space-y-0.5">
                      <dt class="text-[10.5px] text-[var(--subtle)]">{t('choose.stepWidth')}</dt>
                      <dd class="m-0 font-medium text-[var(--ink)]">
                        {config().selection.width === 'default' ? t('specimen.widthDefault') : config().selection.width === 'narrow' ? t('specimen.widthNarrow') : t('specimen.widthSlim')}
                      </dd>
                    </div>
                    <div class="space-y-0.5">
                      <dt class="text-[10.5px] text-[var(--subtle)]">{t('choose.stepLanguage')}</dt>
                      <dd class="m-0 font-medium text-[var(--ink)]">
                        {config().selection.cjk === 'none' ? t('choose.latinOnly') : config().selection.cjk.toUpperCase()}
                      </dd>
                    </div>
                    <div class="space-y-0.5">
                      <dt class="text-[10.5px] text-[var(--subtle)]">{t('choose.stepIcons')}</dt>
                      <dd class="m-0 font-medium text-[var(--ink)]">
                        {config().selection.nerdFont === 'none' ? t('choose.noIcons') : config().selection.nerdFont === 'default' ? 'NF' : `NF ${config().selection.nerdFont}`}
                      </dd>
                    </div>
                    <div class="col-span-2 space-y-0.5 sm:col-span-1">
                      <dt class="text-[10.5px] text-[var(--subtle)]">{t('playground.format')}</dt>
                      <dd class="m-0 font-medium text-[var(--ink)]">
                        {formatLabel(config().build.format, config().build.hinted)}
                      </dd>
                    </div>
                  </dl>

                  <Show when={!downloadable()}>
                    <div class="rounded-md border border-[var(--accent)]/40 bg-[var(--accent-soft)]/50 px-3.5 py-2.5 font-mono text-[12px] text-[var(--ink)]">
                      {t('choose.noPrebuiltMatchNote')}
                    </div>
                  </Show>

                  <Show when={downloadable() && plan().remainingFeatures.length > 0}>
                    <div class="rounded-md border border-[var(--accent)]/35 bg-[var(--accent-soft)]/50 px-3.5 py-2.5 font-mono text-[12px] text-[var(--ink)]">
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
                  <div class="overflow-x-auto pb-0.5">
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
                    <div class="space-y-2.5 rounded-md border border-[var(--border)] bg-[var(--surface)]/80 p-4">
                      <div class="flex flex-wrap items-center justify-between gap-2">
                        <span class="font-mono text-[12px] font-semibold text-[var(--ink)]">
                          {t('choose.advancedFormatTitle')}
                        </span>
                        <span class="font-mono text-[10.5px] text-[var(--subtle)]">
                          {t('choose.staticOptionDesc')}
                        </span>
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
                                  'rounded-full border px-3 py-1.5 font-mono text-[11.5px] transition-colors',
                                  disabled()
                                    ? 'cursor-not-allowed border-dashed border-[var(--border)] bg-[var(--surface)]/45 text-[var(--subtle)] opacity-55'
                                    : active()
                                      ? 'cursor-pointer border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                                      : 'cursor-pointer border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-[var(--ink)]',
                                ]}
                              >
                                {formatLabel(opt.fmt, opt.hinted)}
                              </button>
                            )
                          }}
                        </For>
                      </div>
                      <p class="m-0 font-mono text-[11px] leading-[1.55] text-[var(--subtle)]">
                        {config().selection.width !== 'default'
                          ? t('choose.compactWidthLimitsNote')
                          : t('choose.formatConstraintHint')}
                      </p>
                    </div>

                    {/* Secondary Playground CTA row */}
                    <Show when={downloadable()}>
                      <div class="flex flex-col gap-3 rounded-md border border-[var(--border)] bg-[var(--surface)]/65 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
                        <p class="m-0 font-mono text-[12px] text-[var(--muted)]">
                          {t('choose.playgroundRowDesc')}
                        </p>
                        <a href={playgroundHref()} class="pill-sage h-8 shrink-0 justify-center px-3.5 text-[11.5px]">
                          <span class="i-lucide-sliders-horizontal text-[13px]" />
                          <span>{t('choose.openInPlayground')}</span>
                        </a>
                      </div>
                    </Show>
                  </TabsPanel>

                  <TabsPanel value="package" class="space-y-3 [[hidden]]:hidden">
                    <For each={recipes()}>
                      {(recipe) => (
                        <div class="flex flex-col justify-between gap-3 rounded-md border border-[var(--border)] bg-[var(--surface)] p-4 sm:flex-row sm:items-center">
                          <div class="min-w-0 space-y-1">
                            <div class="flex items-center gap-2 font-mono text-[12px]">
                              <span class="font-semibold text-[var(--ink)]">{recipe.label}</span>
                              <span class="text-[var(--subtle)]">{recipe.platform}</span>
                            </div>
                            <pre class="m-0 overflow-x-auto font-mono text-[12.5px] text-[var(--ink)]">
                              <code>{recipe.command}</code>
                            </pre>
                          </div>
                          <button
                            type="button"
                            onClick={() => copyText(recipe.id, recipe.command)}
                            class="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 self-start rounded-full border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-3 font-mono text-[11.5px] text-[var(--ink)] sm:self-center"
                          >
                            <span
                              class={
                                copiedKey() === recipe.id
                                  ? 'i-lucide-check text-[13px] text-[var(--sage)]'
                                  : 'i-lucide-copy text-[13px]'
                              }
                            />
                            <span>
                              {copiedKey() === recipe.id
                                ? t('install.copiedBtn')
                                : t('install.copyBtn')}
                            </span>
                          </button>
                        </div>
                      )}
                    </For>
                  </TabsPanel>

                  <TabsPanel value="apps" class="[[hidden]]:hidden">
                    <AppConfigCard config={config()} />
                  </TabsPanel>

                  <TabsPanel value="manual" class="space-y-3 [[hidden]]:hidden">
                    <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div class="rounded-md border border-[var(--border)] bg-[var(--surface)] p-4 space-y-1.5">
                        <h4 class="font-mono text-[13px] font-bold text-[var(--ink)]">macOS</h4>
                        <p class="font-mono text-[12px] font-light leading-[1.6] text-[var(--muted)]">
                          {t('choose.manualMac')}
                        </p>
                      </div>
                      <div class="rounded-md border border-[var(--border)] bg-[var(--surface)] p-4 space-y-1.5">
                        <h4 class="font-mono text-[13px] font-bold text-[var(--ink)]">Windows</h4>
                        <p class="font-mono text-[12px] font-light leading-[1.6] text-[var(--muted)]">
                          {t('choose.manualWin')}
                        </p>
                      </div>
                      <div class="rounded-md border border-[var(--border)] bg-[var(--surface)] p-4 space-y-1.5">
                        <h4 class="font-mono text-[13px] font-bold text-[var(--ink)]">Linux</h4>
                        <p class="font-mono text-[12px] font-light leading-[1.6] text-[var(--muted)]">
                          {t('choose.manualLinux')}
                        </p>
                      </div>
                    </div>
                  </TabsPanel>
                </TabsRoot>
              </div>
            </Stepper.Content>

            </div></div>
            <Show when={step() !== 'welcome'}>
            <div class="mt-6 flex shrink-0 items-center justify-between gap-3 border-t border-[var(--border)] pt-4 lg:mt-4">
              <Stepper.Previous class="pill-secondary h-9 cursor-pointer px-4 text-[12px] disabled:(cursor-not-allowed opacity-40)">
                <span class="i-lucide-arrow-left text-[13px]" />
                <span>{t('choose.prevBtn')}</span>
              </Stepper.Previous>

              <div class="flex items-center gap-2.5">
                <Show when={step() !== 'get' && step() !== 'welcome'}>
                  <button
                    type="button"
                    onClick={() => goToStep('get')}
                    class="cursor-pointer font-mono text-[12px] text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
                  >
                    {t('choose.skipToGet')}
                  </button>
                </Show>

                <Show when={step() !== 'get'}>
                  <Stepper.Next class="pill-primary h-9 cursor-pointer px-4 text-[12px]">
                    <span>
                      {step() === 'welcome' ? t('choose.configureBtn') : t('choose.nextBtn')}
                    </span>
                    <span class="i-lucide-arrow-right text-[13px]" />
                  </Stepper.Next>
                </Show>
              </div>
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
      </Stepper.Root>
    </section>
  )
}
