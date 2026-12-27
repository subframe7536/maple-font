import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal } from 'solid-js'

import { type FontWidth, widthFontFamily } from '../data/features'
import {
  CJK_MIXED_SCENES,
  IN_ACTION_AGENT_CODE,
  IN_ACTION_DIFF_LINES,
  IN_ACTION_EDITOR_CODE,
  IN_ACTION_MARKDOWN_CODE,
  type InActionSceneId,
} from '../data/samples'
import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { buildHrefWithConfig, localeToDefaultCjk } from '../lib/font-config'
import { CodeHighlight } from './CodeHighlight'
import { PillTab, PillTabsList, SectionHeader, SegmentedControl, Slider, Switch, TabsPanel, TabsRoot } from './ui'

const CJK_FONT_BY_LOCALE: Record<string, string> = {
  'zh-CN': '"Maple Mono CJK CN", "Maple Mono CJK Subset", ',
  'zh-TW': '"Maple Mono CJK TC", "Maple Mono CJK Subset", ',
  ja: '"Maple Mono CJK JP", "Maple Mono CJK Subset", ',
  ko: '"Maple Mono CJK KR", "Maple Mono CJK Subset", ',
}

export function InActionSection(): JSX.Element {
  const { locale, t } = useI18n()
  const [scene, setScene] = createSignal<InActionSceneId>('agent')
  const [localInvert, setLocalInvert] = createSignal(false)
  const [weight, setWeight] = createSignal(400)
  const [width, setWidth] = createSignal<FontWidth>('default')
  const [ligatures, setLigatures] = createSignal(true)

  const fontStyle = createMemo<JSX.CSSProperties>(() => {
    const cjk = CJK_FONT_BY_LOCALE[locale()] ?? ''
    const nf = scene() === 'terminal' ? '"Maple Preview NF", ' : ''
    return {
      'font-family': `${nf}${cjk}${widthFontFamily(width())}`,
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

  const markdownSample = createMemo(() => {
    if (locale() === 'zh-CN') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.cn.table}`
    if (locale() === 'zh-TW') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.tc.table}`
    if (locale() === 'ja') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.jp.table}`
    if (locale() === 'ko') return `${IN_ACTION_MARKDOWN_CODE}\n\n${CJK_MIXED_SCENES.kr.table}`
    return IN_ACTION_MARKDOWN_CODE
  })

  // Local theme inversion class (dark inside light or light inside dark) without disturbing global theme.
  const frameThemeClass = () =>
    localInvert()
      ? 'bg-[#1b1917] text-[#ece8df] border-[#332f29] [--ink:#ece8df] [--muted:#a19a8e] [--subtle:#787166] [--border:#2b2824] [--surface:#1d1b18] [--surface-elevated:#23201c] [--syn-keyword:#e8836b] [--syn-func:#82b2d9] [--syn-type:#e5c07b] [--syn-string:#9dc28c] [--syn-number:#c69ad6] [--syn-comment:#767067] [--syn-punct:#a69f92] [--syn-accent:#eb8a6e] [--diff-normal-bg:rgba(143,166,142,0.2)] [--diff-default-bg:rgba(224,110,77,0.2)]'
      : 'bg-[var(--surface)]/92 text-[var(--ink)] border-[var(--border)]'

  return (
    <section id="in-action" class="editorial-rule py-20 sm:py-24">
      <div class="section-shell space-y-8">
        <div class="flex flex-wrap items-end justify-between gap-6">
          <SectionHeader
            eyebrow={t('inAction.eyebrow')}
            title={t('inAction.title')}
            copy={t('inAction.copy')}
            class="max-w-[58ch]"
            copyClass="max-w-[54ch]"
          />

          <div class="inview-1 flex flex-wrap items-center gap-3">
            <a href={playgroundHref()} class="pill-secondary h-9 px-4 text-[12px]">
              <span>{t('inAction.openPlayground')}</span>
              <span class="i-lucide-arrow-right text-[13px]" />
            </a>
            <a href={chooseHref()} class="pill-primary h-9 px-4 text-[12px]">
              <span class="i-lucide-download text-[13px]" />
              <span>{t('inAction.getThisFont')}</span>
            </a>
          </div>
        </div>

        <TabsRoot
          value={scene()}
          onValueChange={(val) => setScene(val as InActionSceneId)}
          class="inview-2 space-y-4"
        >
          {/* Compact scene & typography controls bar */}
          <div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
            <div class="max-w-full overflow-x-auto pb-0.5">
              <PillTabsList>
                <PillTab value="agent">{t('inAction.sceneAgent')}</PillTab>
                <PillTab value="editor">{t('inAction.sceneEditor')}</PillTab>
                <PillTab value="terminal">{t('inAction.sceneTerminal')}</PillTab>
                <PillTab value="markdown">{t('inAction.sceneMarkdown')}</PillTab>
                <PillTab value="diff">{t('inAction.sceneDiff')}</PillTab>
              </PillTabsList>
            </div>

            <div class="flex flex-wrap items-center gap-x-5 gap-y-2.5">
              <div class="flex items-center gap-2">
                <span class="font-mono text-[11.5px] text-[var(--muted)]">{t('specimen.weight')}</span>
                <Slider
                  min={200}
                  max={700}
                  step={50}
                  value={weight()}
                  onValueChange={setWeight}
                  ariaLabel={t('specimen.weight')}
                  class="w-24 sm:w-28"
                />
                <span class="w-7 font-mono text-[11px] font-semibold tabular-nums text-[var(--ink)]">
                  {weight()}
                </span>
              </div>

              <SegmentedControl<FontWidth>
                ariaLabel={t('specimen.width')}
                value={width()}
                onValueChange={setWidth}
                options={[
                  { value: 'default', label: t('specimen.widthDefault') },
                  { value: 'narrow', label: t('specimen.widthNarrow') },
                  { value: 'slim', label: t('specimen.widthSlim') },
                ]}
              />

              <label class="flex cursor-pointer items-center gap-2 font-mono text-[11.5px] text-[var(--muted)]">
                <Switch
                  checked={ligatures()}
                  onCheckedChange={setLigatures}
                  ariaLabel={t('specimen.ligatures')}
                />
                <span>{t('specimen.ligatures')}</span>
              </label>

              <button
                type="button"
                aria-label={t('inAction.toggleSurface')}
                aria-pressed={localInvert() ? 'true' : 'false'}
                onClick={() => setLocalInvert((v) => !v)}
                class="inline-flex size-8 cursor-pointer items-center justify-center rounded-full border border-[var(--border)] bg-[var(--surface)] text-[var(--muted)] transition-colors hover:(border-[var(--border-strong)] text-[var(--ink)])"
              >
                <span class="i-lucide-contrast text-[14px]" />
              </button>

              <Show when={weight() !== 400 || width() !== 'default' || !ligatures() || localInvert()}>
                <button
                  type="button"
                  onClick={reset}
                  class="cursor-pointer font-mono text-[11.5px] text-[var(--subtle)] underline decoration-[var(--border-strong)] underline-offset-4 hover:text-[var(--ink)]"
                >
                  {t('playground.reset')}
                </button>
              </Show>
            </div>
          </div>

          {/* Real-font rendered surface */}
          <div class={`overflow-hidden rounded-lg border transition-colors ${frameThemeClass()}`}>
            <div class="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface-elevated)]/70 px-4 py-2.5">
              <div aria-hidden="true" class="flex items-center gap-1.5">
                <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
                <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
                <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
              </div>
              <span class="font-mono text-[11px] text-[var(--subtle)]">
                {scene() === 'agent'
                  ? 'agent-session.md'
                  : scene() === 'editor'
                    ? 'run-task.ts'
                    : scene() === 'terminal'
                      ? 'maple-font — zsh'
                      : scene() === 'markdown'
                        ? 'NOTES.md'
                        : 'resolve-width.diff'}
              </span>
              <span class="font-mono text-[10.5px] tabular-nums text-[var(--subtle)]">
                {width() === 'default' ? '600u' : width() === 'narrow' ? '550u' : '500u'} · w{weight()}
              </span>
            </div>

            <TabsPanel value="agent" class="overflow-x-auto p-5 sm:p-7 [[hidden]]:hidden">
              <div class="space-y-1 text-[13.5px] leading-[1.78] sm:text-[14.5px]" style={fontStyle()}>
                <pre class="m-0 whitespace-pre bg-transparent" style={fontStyle()}>
                  <For each={IN_ACTION_AGENT_CODE.split('\n')}>
                    {(line) => {
                      if (line.startsWith('# ')) {
                        return <div class="font-bold text-[var(--accent)]">{line}</div>
                      }
                      if (line.startsWith('- [x]')) {
                        return (
                          <div>
                            <span class="text-[var(--syn-string)]">- [x]</span>
                            <span>{line.slice(5)}</span>
                          </div>
                        )
                      }
                      if (line.startsWith('- [ ]')) {
                        return (
                          <div>
                            <span class="text-[var(--subtle)]">- [ ]</span>
                            <span>{line.slice(5)}</span>
                          </div>
                        )
                      }
                      if (line.startsWith('Running ')) {
                        return <div class="italic text-[var(--muted)]">{line}</div>
                      }
                      if (line.startsWith('  Read ') || line.startsWith('  Search ') || line.startsWith('  Bash ')) {
                        return (
                          <div>
                            <span class="font-semibold text-[var(--syn-func)]">{line.slice(0, 10)}</span>
                            <span class="text-[var(--ink)]">{line.slice(10)}</span>
                          </div>
                        )
                      }
                      if (line.startsWith('✓ ')) {
                        return <div class="font-semibold text-[var(--syn-string)]">{line}</div>
                      }
                      return <div>{line || ' '}</div>
                    }}
                  </For>
                </pre>
              </div>
            </TabsPanel>

            <TabsPanel value="editor" class="overflow-x-auto p-5 sm:p-7 [[hidden]]:hidden">
              <CodeHighlight
                code={IN_ACTION_EDITOR_CODE}
                showLineNumbers
                class="text-[13.5px] leading-[1.78] sm:text-[14.5px]"
                style={fontStyle()}
              />
            </TabsPanel>

            <TabsPanel value="terminal" class="overflow-x-auto p-5 sm:p-7 [[hidden]]:hidden">
              <pre
                class="m-0 whitespace-pre text-[13px] leading-[1.72] sm:text-[14px]"
                style={fontStyle()}
              >
                <span class="font-semibold text-[var(--syn-type)]">subf</span>
                <span class="text-[var(--muted)]"> in </span>
                <span class="font-semibold text-[var(--syn-func)]">{'\uf07b maple-font'}</span>
                <span class="text-[var(--muted)]"> on </span>
                <span class="font-semibold text-[var(--syn-string)]">{'\uea68 variable'}</span>
                {'\n'}
                <span class="font-bold text-[var(--syn-string)]">&gt;</span>{' '}
                <span>pnpm run typecheck &amp;&amp; uv run ruff check .</span>
                {'\n'}
                <span class="text-[var(--syn-string)]">{'\uf00c'}</span>{' '}
                <span>typecheck passed</span>
                <span class="text-[var(--subtle)]">  (0.41s)</span>
                {'\n'}
                <span class="text-[var(--syn-string)]">{'\uf00c'}</span>{' '}
                <span>All checks passed!</span>
                {'\n\n'}
                <span class="font-bold text-[var(--syn-string)]">&gt;</span>{' '}
                <span>git status --short</span>
                {'\n'}
                <span class="text-[var(--syn-type)]"> M </span>
                <span>{'\ue628 website/src/lib/release-matrix.ts'}</span>
                {'\n'}
                <span class="text-[var(--syn-string)]"> A </span>
                <span>{'\ue628 website/src/components/InActionSection.tsx'}</span>
                {'\n'}
                <span class="text-[var(--syn-func)]"> ? </span>
                <span>{'\ue609 website/src/data/release-assets.json'}</span>
              </pre>
            </TabsPanel>

            <TabsPanel value="markdown" class="overflow-x-auto p-5 sm:p-7 [[hidden]]:hidden">
              <CodeHighlight
                code={markdownSample()}
                lang="markdown"
                class="text-[13.5px] leading-[1.78] sm:text-[14.5px]"
                style={fontStyle()}
              />
            </TabsPanel>

            <TabsPanel value="diff" class="overflow-x-auto py-4 [[hidden]]:hidden">
              <pre
                class="m-0 whitespace-pre text-[13px] leading-[1.75] sm:text-[14px]"
                style={fontStyle()}
              >
                <For each={IN_ACTION_DIFF_LINES}>
                  {(line) => (
                    <div
                      class={`flex min-w-max px-4 sm:px-6 ${
                        line.kind === 'add'
                          ? 'bg-[var(--diff-normal-bg)]'
                          : line.kind === 'del'
                            ? 'bg-[var(--diff-default-bg)]'
                            : ''
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        class="mr-3 w-12 shrink-0 select-none text-[var(--subtle)]"
                      >
                        {line.oldNum.padStart(2, ' ')} {line.newNum.padStart(2, ' ')}
                      </span>
                      <span
                        class={`mr-2 select-none font-bold ${
                          line.kind === 'add'
                            ? 'text-[var(--syn-string)]'
                            : line.kind === 'del'
                              ? 'text-[var(--syn-keyword)]'
                              : 'text-[var(--subtle)]'
                        }`}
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
