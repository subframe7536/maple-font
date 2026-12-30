import type { JSX } from '@solidjs/web'
import { For, Show, createMemo } from 'solid-js'

import { CJK_REGION_BY_KEY, cjkFontFamily, widthFontFamily } from '../../data/features'
import { CHOOSE_PREVIEW_SAMPLES } from '../../data/samples'
import { useI18n } from '../../i18n'
import type { UnifiedFontConfig } from '../../lib/font-config'
import { CodeHighlight } from '../CodeHighlight'
import { PillTab, PillTabsList, Slider, Switch, TabsPanel, TabsRoot } from '../ui'
import type { PreviewMode } from './constants'

export interface ChooseLivePreviewProps {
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
  inDialog?: boolean
}

function nfFileIcon(line: string): string {
  if (line.includes('.ts')) return '\ue628 '
  if (line.includes('.md')) return '\ue609 '
  return '\uf013 '
}

const DIFF_LINE_RE = /^(\s*\d+\s+)([+-])(\s.*)$/

function renderAgentLine(line: string): JSX.Element {
  if (!line) return <span class="block h-[0.9em]">{' '}</span>
  if (line.startsWith('› ')) {
    return (
      <span class="block rounded-xs bg-bg/85 px-1.5 text-ink">
        <span class="font-bold text-accent-ink">{'› '}</span>
        <span class="font-medium">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('  ') && !line.startsWith('  └ ') && !DIFF_LINE_RE.test(line)) {
    return <span class="block rounded-xs bg-bg/85 px-1.5 text-ink">{line}</span>
  }
  const diffMatch = DIFF_LINE_RE.exec(line)
  if (diffMatch) {
    const isAdd = diffMatch[2] === '+'
    return (
      <span
        class={[
          'block rounded-xs px-1',
          isAdd
            ? 'bg-accent-alt/8 text-syn-string'
            : 'bg-accent/8 text-accent-ink',
        ]}
      >
        <span class="text-subtle">{diffMatch[1]}</span>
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
          <span class="text-syn-string">{'• '}</span>
          <span class="font-semibold text-ink">{firstWord}</span>
          <span class="text-muted">{tail}</span>
        </span>
      )
    }
    return (
      <span class="block">
        <span class="text-syn-func">{'• '}</span>
        <span class="text-ink">{rest}</span>
      </span>
    )
  }
  if (line.startsWith('  └ ')) {
    const body = line.slice(4)
    if (body.startsWith('✓ ')) {
      return (
        <span class="block">
          <span class="text-subtle">{'  └ '}</span>
          <span class="text-syn-string">{'✓ '}</span>
          <span class="text-ink">{body.slice(2)}</span>
        </span>
      )
    }
    return (
      <span class="block">
        <span class="text-subtle">{'  └ '}</span>
        <span class="text-muted">{body}</span>
      </span>
    )
  }
  if (line.startsWith('─ ')) {
    return <span class="block text-subtle">{line}</span>
  }
  return <span class="block text-ink">{line}</span>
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
        <span class="font-semibold text-syn-type">subf</span>
        <span class="text-muted"> in </span>
        <span class="font-semibold text-syn-func">
          {hasNerdFont ? '\uf07b maple-font' : 'maple-font'}
        </span>
        <span class="text-muted"> on </span>
        <span class="font-semibold text-syn-string">
          {hasNerdFont ? `\uea68 ${branch}` : branch}
        </span>
      </span>
    )
  }
  if (line.startsWith('❯ ')) {
    return (
      <span class="block">
        <span class="font-bold text-syn-string">{'❯ '}</span>
        <span class="font-medium text-ink">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('## ')) {
    return <span class="block text-syn-type">{line}</span>
  }
  if (line.startsWith('M  ') || line.startsWith('A  ') || line.startsWith('?? ')) {
    const prefix = line.slice(0, 3)
    const rest = line.slice(3)
    const color = line.startsWith('A  ')
      ? 'text-syn-string'
      : line.startsWith('?? ')
        ? 'text-accent-ink'
        : 'text-syn-type'
    return (
      <span class={['block', color]}>
        {prefix}
        {hasNerdFont ? nfFileIcon(rest) : ''}
        <span class="text-ink">{rest}</span>
      </span>
    )
  }
  if (line.startsWith('✓ ')) {
    return (
      <span class="block">
        <span class="text-syn-string">{hasNerdFont ? '\uf00c ' : '✓ '}</span>
        <span class="text-ink">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('● ')) {
    return (
      <span class="block">
        <span class="text-syn-func">{'● '}</span>
        <span class="text-muted">{line.slice(2)}</span>
      </span>
    )
  }
  if (line.startsWith('dist/')) {
    const splitAt = line.indexOf('│')
    if (splitAt > 0) {
      return (
        <span class="block">
          <span class="text-syn-type">{line.slice(0, splitAt)}</span>
          <span class="text-subtle">│</span>
          <span class="text-muted">{line.slice(splitAt + 1)}</span>
        </span>
      )
    }
    return <span class="block text-syn-type">{line}</span>
  }
  if (line.startsWith(' ') && line.includes(' | ')) {
    const barIdx = line.indexOf(' | ')
    const stats = line.slice(barIdx + 3)
    const plusStart = stats.indexOf('+')
    const minusStart = stats.indexOf('-')
    const splitStat = plusStart >= 0 ? plusStart : minusStart
    return (
      <span class="block">
        <span class="text-ink">{line.slice(0, barIdx)}</span>
        <span class="text-subtle">{' | '}</span>
        <Show when={splitStat >= 0} fallback={<span class="text-muted">{stats}</span>}>
          <span class="text-muted">{stats.slice(0, splitStat)}</span>
          <span class="text-syn-string">{minusStart > splitStat ? stats.slice(splitStat, minusStart) : ''}</span>
          <span class="text-accent-ink">{minusStart >= 0 ? stats.slice(minusStart) : ''}</span>
        </Show>
      </span>
    )
  }
  if (line.startsWith('exit ')) {
    return <span class="block font-medium text-syn-string">{line}</span>
  }
  return <span class="block text-muted">{line}</span>
}

export function ChooseLivePreview(props: ChooseLivePreviewProps): JSX.Element {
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
        ? `${cjkFontFamily(CJK_REGION_BY_KEY[cfg.selection.cjk], 'default')}, `
        : ''
    const nfPrefix = cfg.selection.nerdFont !== 'none' ? '"Maple Preview NF", ' : ''
    return `${nfPrefix}${cjkPrefix}${widthFontFamily('default')}`
  })
  const activeFeatureSettings = () => (props.compareDefault ? '"calt" 1' : props.featureSettings)
  const previewTextStyle = createMemo<JSX.CSSProperties>(() => ({
    '--ff': activeFontFamily(),
    'font-feature-settings': activeFeatureSettings(),
    'font-size': `${props.fontSizePx}px`,
    'font-weight': String(props.fontWeight),
    'font-variation-settings': `"wght" ${props.fontWeight}`,
  }))

  return (
    <TabsRoot
      value={props.mode}
      onValueChange={(val) => props.onSelectMode(val as PreviewMode)}
      class={[
        'flex min-h-0 flex-1 flex-col overflow-hidden',
        props.inDialog ? 'border-t border-border bg-surface-elevated' : 'specimen-card h-full',
      ]}
    >
      <div
        class={[
          'card-px flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border py-2.5',
          props.inDialog ? 'bg-surface-elevated' : 'bg-surface-elevated/85',
        ]}
      >
        {/* Optical alignment: pull pill track left (3px border/pad + 12px tab px = 15px) so label aligns with controls and text */}
        <div class="no-scrollbar -ml-[6px] min-w-0 max-w-full overflow-x-auto sm:-ml-[15px]">
          <PillTabsList>
            <PillTab value="agent">{t('choose.previewAgent')}</PillTab>
            <PillTab value="markdown">{t('choose.previewCjk')}</PillTab>
            <PillTab value="code">{t('choose.previewCode')}</PillTab>
            <PillTab value="terminal">{t('choose.previewTerminal')}</PillTab>
          </PillTabsList>
        </div>
        <div class="flex shrink-0 items-center gap-2 font-mono text-xs text-muted">
          <span>{t('choose.compareDefault')}</span>
          <Switch
            checked={props.compareDefault}
            onCheckedChange={props.onCompareDefaultChange}
            ariaLabel={t('choose.compareDefault')}
          />
        </div>
      </div>

      {/* Preview typography controls: size & weight sliders */}
      <div class="card-px grid shrink-0 grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-2.5 border-b border-border bg-surface/75 py-3 font-mono text-xs text-muted sm:(grid-cols-2 gap-x-6 py-2)">
        <div class="contents sm:(flex min-w-0 items-center gap-2.5)">
          <span class="shrink-0">{t('specimen.weight')}</span>
          <div class="flex min-w-0 flex-1 items-center gap-3">
            <Slider
              min={100}
              max={800}
              step={50}
              value={props.fontWeight}
              onValueChange={props.onFontWeightChange}
              tone="accent"
              ariaLabel={t('specimen.weight')}
              class="min-w-0 flex-1"
            />
            <span class="w-9 shrink-0 text-right font-semibold tabular-nums text-ink sm:w-8 sm:text-left">
              {props.fontWeight}
            </span>
          </div>
        </div>
        <div class="contents sm:(flex min-w-0 items-center gap-2.5)">
          <span class="shrink-0">{t('specimen.size')}</span>
          <div class="flex min-w-0 flex-1 items-center gap-3">
            <Slider
              min={11}
              max={20}
              step={1}
              value={props.fontSizePx}
              onValueChange={props.onFontSizeChange}
              tone="accent-alt"
              ariaLabel={t('specimen.size')}
              class="min-w-0 flex-1"
            />
            <span class="w-9 shrink-0 text-right font-semibold tabular-nums text-ink sm:text-left">
              {props.fontSizePx}px
            </span>
          </div>
        </div>
      </div>

      <div
        class="flex min-h-[320px] flex-1 flex-col overflow-hidden leading-relaxed text-ink lg:min-h-0"
        style={previewTextStyle()}
      >
        <TabsPanel value="agent" class="flex min-h-0 flex-1 flex-col [[hidden]]:hidden">
          <div class="card-px min-h-0 flex-1 overflow-auto pt-3.5 pb-2.5 sm:pt-4">
            <pre
              class="m-0 overflow-x-auto whitespace-pre font-mono leading-normal"
              style={previewTextStyle()}
            >
              <For each={agentLines()} keyed={false}>
                {(line) => <AgentLine line={line()} />}
              </For>
            </pre>
          </div>
          <div class="card-px shrink-0 border-t border-border bg-surface-elevated/65 pt-3 pb-2.5">
            <div class="flex items-center justify-between gap-2 rounded-sm border border-border-strong bg-surface px-3 py-2 text-xs">
              <div class="flex min-w-0 items-center gap-2">
                <span class="shrink-0 font-bold text-accent-ink">›</span>
                <span class="truncate text-subtle">{sample().agentPromptPlaceholder}</span>
              </div>
              <span class="shrink-0 rounded-xs border border-border px-1.5 py-0.5 text-xs text-subtle">
                ↵
              </span>
            </div>
            <p class="m-0 mt-1.5 truncate px-1 text-xs text-subtle">
              {sample().agentStatusHint}
            </p>
          </div>
        </TabsPanel>
        <TabsPanel value="markdown" class="card-px card-py min-h-0 flex-1 overflow-auto [[hidden]]:hidden">
          <CodeHighlight
            code={sample().markdown}
            lang="markdown"
            class="leading-relaxed"
            style={previewTextStyle()}
          />
          <Show when={props.config.selection.cjk === 'none'}>
            <p class="mt-3 font-mono text-xs text-subtle">
              {t('choose.cjkOffPreviewNote')}
            </p>
          </Show>
        </TabsPanel>
        <TabsPanel value="code" class="card-px card-py min-h-0 flex-1 overflow-auto [[hidden]]:hidden">
          <CodeHighlight
            code={sample().code}
            showLineNumbers
            class="leading-relaxed"
            style={previewTextStyle()}
          />
        </TabsPanel>
        <TabsPanel value="terminal" class="card-px card-py min-h-0 flex-1 overflow-auto [[hidden]]:hidden">
          <pre
            class="m-0 overflow-x-auto whitespace-pre font-mono leading-relaxed"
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
        <div class="card-px flex flex-wrap items-center justify-between gap-3 border-t border-border bg-bg/70 py-3">
          <div class="min-w-0 space-y-0.5">
            <div class="flex items-center gap-2">
              <span class="truncate font-mono text-xs font-semibold text-ink">
                {props.archiveName}
              </span>
              <span
                class={[
                  'shrink-0 rounded-full px-2 py-0.5 font-mono text-xs font-medium uppercase tracking-wide',
                  props.channel === 'beta'
                    ? 'bg-accent-soft text-accent-ink'
                    : 'bg-accent-alt-soft text-accent-alt',
                ]}
              >
                {props.channel === 'beta' ? t('choose.beta') : t('choose.stable')}
              </span>
            </div>
            <p class="font-mono text-xs text-subtle">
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
              class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-border-strong bg-surface-elevated px-3 font-mono text-xs font-medium text-ink transition-colors hover:(border-accent text-accent-ink)"
            >
              <span class="i-lucide-download text-sm" />
              <span>{t('choose.downloadZip')}</span>
            </a>
          </Show>
        </div>
      </Show>
    </TabsRoot>
  )
}
