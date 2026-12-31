import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal, onSettled } from 'solid-js'

import { CJK_REGION_BY_LOCALE, cjkFontFamily, type FontWidth, widthFontFamily } from '../data/features'
import {
  CJK_MIXED_SCENES,
  IN_ACTION_AGENT_TOOL_CALLS,
  IN_ACTION_DIFF_LINES,
  IN_ACTION_EDITOR_CODE,
  IN_ACTION_MARKDOWN_CODE,
  type InActionSceneId,
} from '../data/samples'
import { useSiteTheme } from '../hooks/use-theme.tsx'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { buildHrefWithConfig, localeToDefaultCjk } from '../lib/font-config'
import { CodeHighlight } from './CodeHighlight'
import { PillTab, PillTabsList, SampleCardControls, SampleCardHeader, SectionHeader, SegmentedControl, Slider, Switch, TabsPanel, TabsRoot } from './ui'

interface SurfaceToggleButtonProps {
  label: string
  inverted: boolean
  effectiveSurface: 'light' | 'dark'
  onToggle: () => void
  class?: string
}

function SurfaceToggleButton(props: SurfaceToggleButtonProps): JSX.Element {
  return (
    <button
      type="button"
      aria-label={props.label}
      aria-pressed={props.inverted ? 'true' : 'false'}
      title={props.label}
      onClick={props.onToggle}
      class={[
        'size-8 shrink-0 cursor-pointer items-center justify-center rounded-full border transition-colors focus-visible:(outline-2 outline-accent outline-offset-2)',
        props.inverted
          ? 'border-accent/50 bg-accent-soft text-accent-ink'
          : 'border-border-strong bg-surface text-muted hover:(border-ink/30 text-ink)',
        props.class,
      ]}
    >
      <span
        class={[
          props.effectiveSurface === 'dark' ? 'i-lucide-sun' : 'i-lucide-moon',
          'text-sm',
        ]}
      />
    </button>
  )
}

const IN_ACTION_SCENE_KEY = 'maple-font:in-action-scene:v1'
const VALID_IN_ACTION_SCENES: readonly InActionSceneId[] = [
  'agent',
  'editor',
  'terminal',
  'markdown',
  'diff',
]

export function InActionSection(): JSX.Element {
  const { locale, t } = useI18n()
  const { theme } = useSiteTheme()
  const [scene, setScene] = createSignal<InActionSceneId>('agent')
  const [localInvert, setLocalInvert] = createSignal(false)

  onSettled(() => {
    if (typeof window === 'undefined') return
    try {
      const saved = window.sessionStorage.getItem(IN_ACTION_SCENE_KEY) as InActionSceneId | null
      if (saved && VALID_IN_ACTION_SCENES.includes(saved)) {
        setScene(saved)
      }
    } catch {
      // Ignore storage access errors.
    }
  })

  const selectScene = (next: InActionSceneId) => {
    setScene(next)
    if (typeof window === 'undefined') return
    try {
      window.sessionStorage.setItem(IN_ACTION_SCENE_KEY, next)
    } catch {
      // Ignore storage quota or privacy restrictions.
    }
  }
  const [weight, setWeight] = createSignal(400)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [ligatures, setLigatures] = createSignal(true)
  const [expandedToolIds, setExpandedToolIds] = createSignal<Set<string>>(new Set(['edit']))

  const effectiveSurface = () =>
    localInvert() ? (theme() === 'dark' ? 'light' : 'dark') : theme()
  const hasCustomizations = () =>
    weight() !== 400 || width() !== 'default' || !ligatures() || localInvert()

  const toggleToolCall = (id: string) => {
    setExpandedToolIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const fontStyle = createMemo<JSX.CSSProperties>(() => {
    const region = CJK_REGION_BY_LOCALE[locale()]
    const cjk = region ? `${cjkFontFamily(region, width())}, ` : ''
    const nf = scene() === 'terminal' ? '"Maple Preview NF", ' : ''
    return {
      '--ff': `${nf}${cjk}${widthFontFamily(width())}`,
      'font-weight': String(weight()),
      'font-variation-settings': `"wght" ${weight()}`,
      'font-feature-settings': ligatures() ? '"calt" 1' : '"calt" 0',
      'font-variant-ligatures': ligatures() ? 'contextual' : 'none',
    }
  })

  const configQuery = createMemo(() => ({
    selection: {
      width: width(),
      ligature: ligatures(),
      cjk: localeToDefaultCjk(locale()),
      nerdFont: scene() === 'terminal' || locale() !== 'en' ? ('default' as const) : ('none' as const),
    },
    preview: {
      weight: weight(),
    },
  }))

  const playgroundHref = createMemo(() =>
    buildHrefWithConfig(buildPlaygroundPath(locale()), configQuery()),
  )
  const chooseHref = createMemo(() =>
    buildHrefWithConfig(buildChoosePath(locale()), configQuery()),
  )

  const reset = () => {
    setWeight(400)
    setWidth('default')
    setLigatures(true)
    setLocalInvert(false)
  }

  const editorSample = createMemo(() =>
    IN_ACTION_EDITOR_CODE.replace(/^\/\/.*$/m, t('inAction.editorComment')),
  )

  const markdownSample = createMemo(() => {
    if (locale() === 'zh-CN') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.cn.table}`
    if (locale() === 'zh-TW') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.tc.table}`
    if (locale() === 'ja') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.jp.table}`
    if (locale() === 'ko') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.kr.table}`
    return IN_ACTION_MARKDOWN_CODE
  })

  return (
    <section id="in-action" class="editorial-section">
      <div class="section-shell space-y-8">
        <div class="text-rail-x flex flex-wrap items-end justify-between gap-4 sm:gap-6">
          <SectionHeader
            inset={false}
            eyebrow={t('inAction.eyebrow')}
            title={t('inAction.title')}
          />

          <div class="inview-1 flex flex-wrap items-center gap-3">
            <a href={playgroundHref()} class="pill-accent-alt h-9 px-4 text-xs">
              <span>{t('inAction.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-sm" />
            </a>
            <a href={chooseHref()} class="pill-secondary h-9 px-4 text-xs">
              <span class="i-lucide-download text-sm" />
              <span>{t('inAction.getThisFont')}</span>
            </a>
          </div>
        </div>

        <TabsRoot
          value={scene()}
          onValueChange={(val) => selectScene(val as InActionSceneId)}
          class="inview-2 specimen-card overflow-hidden"
        >
          {/* Row 1: Scene tabs + preview surface theme toggle */}
          <SampleCardHeader class="flex-nowrap gap-2 sm:gap-3">
            {/* Desktop optical alignment: pull pill track left (3px border/pad + 12px tab px = 15px) so label text aligns with the text rail */}
            <div class="no-scrollbar min-w-0 flex-1 overflow-x-auto sm:-ml-[15px]">
              <PillTabsList>
                <PillTab value="agent">{t('inAction.sceneAgent')}</PillTab>
                <PillTab value="editor">{t('inAction.sceneEditor')}</PillTab>
                <PillTab value="terminal">{t('inAction.sceneTerminal')}</PillTab>
                <PillTab value="markdown">{t('inAction.sceneMarkdown')}</PillTab>
                <PillTab value="diff">{t('inAction.sceneDiff')}</PillTab>
              </PillTabsList>
            </div>

            <SurfaceToggleButton
              label={t('inAction.toggleSurface')}
              inverted={localInvert()}
              effectiveSurface={effectiveSurface()}
              onToggle={() => setLocalInvert((v) => !v)}
              class="hidden sm:inline-flex"
            />
          </SampleCardHeader>

          {/* Row 2: Live typography controls */}
          <SampleCardControls layout="responsive-grid">
            <div class="contents sm:flex sm:items-center sm:gap-2.5">
              <span class="font-medium text-muted">
                {t('specimen.weight')}
              </span>
              <div class="flex min-w-0 items-center gap-2.5">
                <Slider
                  min={200}
                  max={700}
                  step={50}
                  value={weight()}
                  onValueChange={setWeight}
                  tone="accent"
                  ariaLabel={t('specimen.weight')}
                  class="min-w-0 flex-1 sm:w-28 sm:flex-none"
                />
                <span class="w-8 shrink-0 text-right font-semibold tabular-nums text-ink sm:w-7 sm:text-left">
                  {weight()}
                </span>
              </div>
            </div>

            <div class="contents sm:flex sm:items-center sm:gap-2.5">
              <span class="font-medium text-muted">
                {t('specimen.width')}
              </span>
              <SegmentedControl<FontWidth>
                ariaLabel={t('specimen.width')}
                value={width()}
                onValueChange={setWidth}
                class="w-full sm:w-auto"
                options={[
                  {
                    value: 'default',
                    label: t('specimen.widthDefault'),
                    style: { '--ff': widthFontFamily('default') },
                  },
                  {
                    value: 'narrow',
                    label: t('specimen.widthNarrow'),
                    style: { '--ff': widthFontFamily('narrow') },
                  },
                  {
                    value: 'slim',
                    label: t('specimen.widthSlim'),
                    style: { '--ff': widthFontFamily('slim') },
                  },
                ]}
              />
            </div>

            <div class="col-span-2 flex items-center justify-between gap-3 pt-0.5 sm:contents">
              <label class="flex cursor-pointer items-center gap-2 font-medium text-muted select-none">
                <Switch
                  checked={ligatures()}
                  onCheckedChange={setLigatures}
                  ariaLabel={t('specimen.ligatures')}
                  surface="surface"
                />
                <span>{t('specimen.ligatures')}</span>
              </label>

              <div class="flex shrink-0 items-center gap-3 sm:contents">
                <Show when={hasCustomizations()}>
                  <button
                    type="button"
                    onClick={reset}
                    class="cursor-pointer font-mono text-xs text-subtle underline decoration-border-strong underline-offset-4 transition-colors hover:text-ink sm:ml-auto"
                  >
                    {t('playground.reset')}
                  </button>
                </Show>

                <SurfaceToggleButton
                  label={t('inAction.toggleSurface')}
                  inverted={localInvert()}
                  effectiveSurface={effectiveSurface()}
                  onToggle={() => setLocalInvert((v) => !v)}
                  class="inline-flex sm:hidden"
                />
              </div>
            </div>
          </SampleCardControls>

          {/* Real-font rendered surface (scopes all light/dark CSS tokens independently) */}
          <div
            data-surface={effectiveSurface()}
            class="bg-surface text-ink transition-colors"
          >
            <TabsPanel value="agent" class="card-px card-py overflow-x-auto [[hidden]]:hidden">
              <div class="space-y-4 text-sm leading-relaxed" style={fontStyle()}>
                {/* User prompt */}
                <div class="flex items-start gap-2.5">
                  <span class="shrink-0 font-bold text-accent-ink">&gt;</span>
                  <p class="m-0 font-medium text-ink">{t('inAction.agentPrompt')}</p>
                </div>

                {/* Expandable tool calls */}
                <div class="space-y-1.5 border-l-2 border-border-strong pl-3.5">
                  <For each={IN_ACTION_AGENT_TOOL_CALLS}>
                    {(call) => {
                      const isOpen = () => expandedToolIds().has(call.id)
                      return (
                        <div class="rounded-sm border border-border bg-surface-elevated transition-colors">
                          <button
                            type="button"
                            aria-expanded={isOpen() ? 'true' : 'false'}
                            onClick={() => toggleToolCall(call.id)}
                            class="flex w-full cursor-pointer items-center justify-between gap-3 px-3 py-1.5 text-left transition-colors hover:bg-bg/50"
                          >
                            <span class="flex min-w-0 items-center gap-2">
                              <span
                                class={['i-lucide-chevron-right shrink-0 text-xs text-subtle transition-transform', { 'rotate-90': isOpen() }]}
                              />
                              <span class="shrink-0 font-semibold text-syn-func">
                                {call.tool}
                              </span>
                              <span class="truncate text-ink">{call.target}</span>
                            </span>
                            <span class="shrink-0 text-xs text-subtle">
                              {call.summary}
                            </span>
                          </button>
                          <Show when={isOpen()}>
                            <pre
                              class="m-0 overflow-x-auto border-t border-border bg-bg/75 px-3 py-2 text-xs leading-relaxed text-muted transition-colors"
                              style={fontStyle()}
                            >
                              {call.detail}
                            </pre>
                          </Show>
                        </div>
                      )
                    }}
                  </For>
                </div>

                {/* Assistant reply */}
                <div class="space-y-1">
                  <p class="m-0 text-ink">{t('inAction.agentReply')}</p>
                  <p class="m-0 font-semibold text-syn-string">
                    ✓ 14 focus tests passed (0.38s) · Escape &amp; backdrop restore trigger focus
                  </p>
                </div>
              </div>
            </TabsPanel>

            <TabsPanel value="editor" class="card-px card-py overflow-x-auto [[hidden]]:hidden">
              <CodeHighlight
                code={editorSample()}
                showLineNumbers
                class="text-sm leading-relaxed"
                style={fontStyle()}
              />
            </TabsPanel>

            <TabsPanel value="terminal" class="card-px card-py overflow-x-auto [[hidden]]:hidden">
              <pre
                class="m-0 whitespace-pre text-sm leading-relaxed"
                style={fontStyle()}
              >
                <span class="font-semibold text-syn-type">subf</span>
                <span class="text-muted"> in </span>
                <span class="font-semibold text-syn-func">{'\uf07b maple-font'}</span>
                <span class="text-muted"> on </span>
                <span class="font-semibold text-syn-string">{'\uea68 variable'}</span>
                {'\n'}
                <span class="font-bold text-syn-string">&gt;</span>{' '}
                <span>pnpm test dialog.focus.test.ts</span>
                {'\n'}
                <span class="text-syn-string">{'\uf00c'}</span>{' '}
                <span>restores trigger focus on Escape</span>
                <span class="text-subtle">  (18ms)</span>
                {'\n'}
                <span class="text-syn-string">{'\uf00c'}</span>{' '}
                <span>14 passed (0.38s)</span>
                {'\n\n'}
                <span class="font-bold text-syn-string">&gt;</span>{' '}
                <span>git status --short</span>
                {'\n'}
                <span class="text-syn-type"> M </span>
                <span>{'\ue628 src/components/dialog.tsx'}</span>
                {'\n'}
                <span class="text-syn-string"> A </span>
                <span>{'\ue628 src/components/dialog.focus.test.ts'}</span>
                {'\n'}
                <span class="text-syn-func"> M </span>
                <span>{'\ue609 docs/dialog-focus.md'}</span>
              </pre>
            </TabsPanel>

            <TabsPanel value="markdown" class="card-px card-py overflow-x-auto [[hidden]]:hidden">
              <CodeHighlight
                code={markdownSample()}
                lang="markdown"
                class="text-sm leading-relaxed"
                style={fontStyle()}
              />
            </TabsPanel>

            <TabsPanel value="diff" class="overflow-x-auto py-5 sm:py-6 [[hidden]]:hidden">
              <pre
                class="m-0 whitespace-pre text-sm leading-relaxed"
                style={fontStyle()}
              >
                <For each={IN_ACTION_DIFF_LINES}>
                  {(line) => (
                    <div
                      class={[
                        'card-px flex min-w-max',
                        {
                          'bg-diff-normal-bg': line.kind === 'add',
                          'bg-diff-default-bg': line.kind === 'del',
                        },
                      ]}
                    >
                      <span
                        aria-hidden="true"
                        class="mr-3 w-12 shrink-0 select-none text-subtle"
                      >
                        {line.oldNum.padStart(2, ' ')} {line.newNum.padStart(2, ' ')}
                      </span>
                      <span
                        class={[
                          'mr-2 select-none font-bold',
                          line.kind === 'add'
                            ? 'text-syn-string'
                            : line.kind === 'del'
                              ? 'text-syn-keyword'
                              : 'text-subtle',
                        ]}
                      >
                        {line.kind === 'add' ? '+' : line.kind === 'del' ? '-' : ' '}
                      </span>
                      <span>{line.text || ' '}</span>
                    </div>
                  )}
                </For>
              </pre>
            </TabsPanel>
          </div>
        </TabsRoot>
      </div>
    </section>
  )
}
