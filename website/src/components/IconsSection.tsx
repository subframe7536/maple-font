import type { JSX } from '@solidjs/web'
import { For, Show, createSignal } from 'solid-js'

import { type NerdFontIconSample, NERD_FONT_ICON_SAMPLES } from '../data/showcase'
import { useI18n } from '../i18n'
import { TYPEWRITER_SPEED, TypewriterText } from './TypewriterText'
import { SectionHeader, Switch, Tooltip, TooltipContent, TooltipTrigger } from './ui'

type TermIconKind = 'text' | 'python' | 'markdown' | 'folder' | 'scripts' | 'lock' | 'rust' | 'json' | 'ts'

interface TerminalPaneProps {
  title: string
  class?: string
  children: (iconChar: (glyph: string) => string) => JSX.Element
}

function TerminalPane(props: TerminalPaneProps): JSX.Element {
  const { t } = useI18n()
  const [iconsOn, setIconsOn] = createSignal(true)
  const iconChar = (glyph: string) => (iconsOn() ? glyph : '□')
  return (
    <div class={['specimen-card flex flex-col overflow-hidden', props.class]}>
      <div class="flex items-center justify-between border-b border-border bg-surface-elevated/85 px-4 py-2">
        <div aria-hidden="true" class="flex items-center gap-1.5">
          <span class="size-2.5 rounded-full bg-border-strong" />
          <span class="size-2.5 rounded-full bg-border-strong" />
          <span class="size-2.5 rounded-full bg-border-strong" />
        </div>
        <span class="font-mono text-xs text-subtle">{props.title}</span>
        <div class="inline-flex items-center gap-1.5">
          <Tooltip>
            <TooltipTrigger
              type="button"
              class="cursor-help font-mono text-xs text-subtle underline decoration-dotted decoration-border-strong underline-offset-2"
            >
              NF
            </TooltipTrigger>
            <TooltipContent>{t('icons.toggleIcons')}</TooltipContent>
          </Tooltip>
          <Switch
            checked={iconsOn()}
            onCheckedChange={setIconsOn}
            ariaLabel={`${props.title}: ${t('icons.toggleIcons')}`}
          />
        </div>
      </div>
      <div class="flex-1 overflow-x-auto [container-type:inline-size]">{props.children(iconChar)}</div>
    </div>
  )
}

interface TerminalRow {
  perms: string
  size: string
  date: string
  icon: TermIconKind
  name: string
  isDir?: boolean
}

const TERMINAL_ROWS: readonly TerminalRow[] = [
  { perms: '.rw-r--r--', size: '4.3K', date: '01-23', icon: 'text', name: 'OFL.txt' },
  { perms: '.rw-r--r--', size: '1.1K', date: '12-24', icon: 'rust', name: 'Cargo.toml' },
  { perms: '.rw-r--r--', size: '3.4K', date: '12-23', icon: 'json', name: 'config.json' },
  { perms: '.rw-r--r--', size: '2.0K', date: '12-23', icon: 'python', name: 'pyproject.toml' },
  { perms: '.rw-r--r--', size: '1.8K', date: '12-26', icon: 'python', name: 'build.py' },
  { perms: '.rw-r--r--', size: '1.2K', date: '12-26', icon: 'python', name: 'task.py' },
  { perms: '.rw-r--r--', size: ' 11K', date: '11-14', icon: 'markdown', name: 'README.md' },
  { perms: 'drwxr-xr-x', size: '384B', date: '12-25', icon: 'folder', name: 'crates', isDir: true },
  { perms: 'drwxr-xr-x', size: '480B', date: '12-25', icon: 'scripts', name: 'scripts', isDir: true },
  { perms: 'drwxr-xr-x', size: '832B', date: '12-23', icon: 'folder', name: 'sources', isDir: true },
  { perms: '.rw-r--r--', size: '209K', date: '12-23', icon: 'lock', name: 'uv.lock' },
  { perms: 'drwxr-xr-x', size: '608B', date: '12-26', icon: 'folder', name: 'website', isDir: true },
]

const TERM_NF_GLYPHS: Record<TermIconKind, string> = {
  text: '\uf15c',
  python: '\ue606',
  markdown: '\ue609',
  folder: '\uf07b',
  scripts: '\uea85',
  lock: '\uf023',
  rust: '\ue7a8',
  json: '\ue60b',
  ts: '\ue628',
}

interface VariantRow {
  id: 'default' | 'mono' | 'propo'
  label: string
  fontFamily: string
  inlineFontFamily: string
  headingClass: string
  borderClass: string
  barClass: string
  barUnits: (item: NerdFontIconSample) => number
  advanceUnits: (item: NerdFontIconSample) => number
  inviewClass: 'inview-1' | 'inview-2' | 'inview-3'
}

const VARIANT_ROWS: readonly VariantRow[] = [
  {
    id: 'default',
    label: 'NF (Default)',
    fontFamily: '"Maple Preview NF"',
    inlineFontFamily: '"Maple Preview NF", "Maple Mono VF", monospace',
    headingClass: 'text-accent-alt',
    borderClass: 'border-accent-alt/70',
    barClass: 'bg-accent-alt',
    barUnits: (item) => item.inkWidth,
    advanceUnits: () => 600,
    inviewClass: 'inview-1',
  },
  {
    id: 'mono',
    label: 'NF Mono',
    fontFamily: '"Maple Preview NF Mono"',
    inlineFontFamily: '"Maple Preview NF Mono", "Maple Mono VF", monospace',
    headingClass: 'text-syn-func',
    borderClass: 'border-syn-func/70',
    barClass: 'bg-syn-func',
    barUnits: () => 600,
    advanceUnits: () => 600,
    inviewClass: 'inview-2',
  },
  {
    id: 'propo',
    label: 'NF Propo',
    fontFamily: '"Maple Preview NF Propo"',
    inlineFontFamily: '"Maple Preview NF Propo", "Maple Mono VF", monospace',
    headingClass: 'text-syn-type',
    borderClass: 'border-syn-type/70',
    barClass: 'bg-syn-type',
    barUnits: (item) => item.inkWidth,
    advanceUnits: (item) => item.inkWidth,
    inviewClass: 'inview-3',
  },
]

const TERM_FONT_STYLE: JSX.CSSProperties = {
  '--ff': '"Maple Preview NF", "Maple Mono VF", monospace',
  'font-feature-settings': 'normal',
  'font-variation-settings': 'normal',
}

function permCharClass(ch: string): string {
  if (ch === 'd') return 'text-syn-func font-semibold'
  if (ch === 'r') return 'text-syn-type'
  if (ch === 'w') return 'text-syn-keyword'
  if (ch === 'x') return 'text-syn-string'
  return 'text-subtle'
}

export function IconsSection(): JSX.Element {
  const { t } = useI18n()
  const [detailsOpen, setDetailsOpen] = createSignal(false)

  const shortDescFor = (id: VariantRow['id']) => {
    if (id === 'default') return t('icons.nfDefaultShort')
    if (id === 'mono') return t('icons.nfMonoShort')
    return t('icons.nfPropoShort')
  }

  const descFor = (id: VariantRow['id']) => {
    if (id === 'default') return t('icons.nfDefaultDesc')
    if (id === 'mono') return t('icons.nfMonoDesc')
    return t('icons.nfPropoDesc')
  }

  return (
    <section id="icons" class="editorial-section">
      <div class="section-shell space-y-8">
        <SectionHeader
          eyebrow={t('icons.eyebrow')}
          title={t('icons.title')}
          dotTone="accent-alt"
        />

        {/* Multi-window Nerd Font terminal showcase (unified 12px font size, tight gaps, no horizontal scrollbars) */}
        <div class="inview-1 space-y-5 sm:space-y-6">
          {/* Row 1: Agent CLI (left) + Prompt & ls (right) */}
          <div class="grid grid-cols-1 gap-5 sm:gap-6 md:grid-cols-[minmax(0,1.18fr)_minmax(0,1fr)]">
            <TerminalPane title="maple-agent — cli">
              {(iconChar) => (
              <pre
                class="card-px m-0 whitespace-pre py-4 font-mono icon-demo-code leading-relaxed"
                style={TERM_FONT_STYLE}
              >
                <span class="text-subtle">{'╭──────────────────────────────────────────────────╮\n│ '}</span>
                <span class="font-semibold text-accent-ink">{iconChar('\uf013')}</span>
                <span class="font-semibold text-ink">{' maple-agent'}</span>
                <span class="text-subtle">{' · '}</span>
                <span class="text-syn-string">{`${iconChar('\ue0a0')} variable`}</span>
                <span class="text-subtle">{' · '}</span>
                <span class="text-syn-func">{`${iconChar('\uf017')} 0.82s`}</span>
                <span class="text-subtle">{'             │\n╰──────────────────────────────────────────────────╯\n\n'}</span>
                <span class="font-bold text-accent-ink">{'❯ '}</span>
                <span class="font-semibold text-ink">{'Tighten statusline icon spacing\n\n'}</span>
                <span class="text-syn-func">{`  ▸ ${iconChar('\uf15c')} Read    `}</span>
                <span class="text-muted">{'components/IconsSection.tsx\n'}</span>
                <span class="text-syn-type">{`  ▸ ${iconChar('\uf002')} Search  `}</span>
                <span class="text-muted">{'"statusline" (3 matches)\n'}</span>
                <span class="text-syn-keyword">{`  ▸ ${iconChar('\ue628')} Edit    `}</span>
                <span class="text-ink">{'IconsSection.tsx '}</span>
                <span class="text-syn-string">{'(+13 '}</span>
                <span class="text-syn-keyword">{'-24)'}</span>
                {'\n'}
                <span class="text-syn-string">{`  ▸ ${iconChar('\uf013')} Run     `}</span>
                <span class="text-muted">{'pnpm run typecheck && build\n\n'}</span>
                <span class="font-semibold text-syn-string">{`  ${iconChar('\uf00c')} Build passed`}</span>
                <span class="text-muted">{' · 25 routes in 1.42s\n'}</span>
                <span class="text-syn-type">{`  ${iconChar('\uea74')} 0 errors`}</span>
                <span class="text-subtle">{' · '}</span>
                <span class="text-syn-string">{'git diff --check clean\n\n'}</span>
                <span class="text-border-strong">{'────────────────────────────────────────────────────\n'}</span>
                <span class="font-bold text-accent-ink">{'❯ '}</span>
                <span class="text-subtle">{'Ask anything…                               '}</span>
                <span class="text-syn-func">{'/model\n'}</span>
                <span class="text-border-strong">{'────────────────────────────────────────────────────'}</span>
              </pre>
              )}
            </TerminalPane>

            <TerminalPane title="maple-font — zsh">
              {(iconChar) => (
              <pre
                class="card-px m-0 whitespace-pre bg-transparent py-4 font-mono icon-demo-code leading-relaxed"
                style={TERM_FONT_STYLE}
              >
                <span class="font-semibold text-syn-type">subf</span>
                <span class="text-muted">{' in '}</span>
                <span class="font-semibold text-syn-func">{`${iconChar('\uf07b')} maple-font`}</span>
                <span class="text-muted">{' on '}</span>
                <span class="font-semibold text-syn-string">{`${iconChar('\uea68')} variable`}</span>
                <span class="text-muted">{' v8.0'}</span>
                {'\n'}
                <span class="font-bold text-syn-string">&gt;</span>
                <span class="text-syn-string">{' ll'}</span>
                {'\n\n'}
                <For each={TERMINAL_ROWS}>
                  {(row, idx) => (
                    <>
                      <For each={Array.from(row.perms)} keyed={false}>
                        {(ch) => <span class={permCharClass(ch())}>{ch()}</span>}
                      </For>
                      <span class="text-syn-type">{` ${row.size}`}</span>
                      <span class="text-syn-string">{` ${row.date}`}</span>
                      <span
                        class={
                          row.isDir
                            ? 'font-semibold text-syn-func'
                            : 'text-ink'
                        }
                      >
                        {` ${iconChar(TERM_NF_GLYPHS[row.icon])} ${row.name}`}
                      </span>
                      {idx() < TERMINAL_ROWS.length - 1 ? '\n' : ''}
                    </>
                  )}
                </For>
              </pre>
              )}
            </TerminalPane>
          </div>

          {/* Row 2: File tree + (Statusline & Box/Progress stacked) */}
          <div class="grid grid-cols-1 gap-5 sm:gap-6 md:grid-cols-[minmax(0,0.4fr)_minmax(0,0.6fr)]">
            <TerminalPane title="tree">
              {(iconChar) => (
              <pre
                class="card-px m-0 whitespace-pre py-4 font-mono icon-demo-code leading-relaxed"
                style={TERM_FONT_STYLE}
              >
                <span class="font-semibold text-syn-func">{`${iconChar('\uf07c')} maple-font`}</span>
                {'\n'}
                {`├── `}<span class="text-syn-func">{`${iconChar('\uf07b')} crates`}</span>{'\n'}
                {`│   ├── `}<span class="text-syn-func">{`${iconChar('\uf07b')} maple-font-core`}</span>{'\n'}
                {`│   │   ├── `}<span class="text-syn-accent">{`${iconChar('\ue7a8')} transform.rs`}</span>{'\n'}
                {`│   │   └── `}<span class="text-syn-type">{`${iconChar('\ue7a8')} Cargo.toml`}</span>{'\n'}
                {`│   └── `}<span class="text-syn-func">{`${iconChar('\uf07b')} maple-font-wasm`}</span>{'\n'}
                {`├── `}<span class="text-syn-func">{`${iconChar('\uf07b')} scripts`}</span>{'\n'}
                {`│   └── `}<span class="text-syn-string">{`${iconChar('\ue606')} master_transform.py`}</span>{'\n'}
                {`├── `}<span class="text-syn-func">{`${iconChar('\uf07b')} website`}</span>{'\n'}
                {`│   ├── `}<span class="text-syn-func">{`${iconChar('\uf07b')} src/components`}</span>{'\n'}
                {`│   │   ├── `}<span class="text-syn-type">{`${iconChar('\ue628')} ExportDialogContent.tsx`}</span>{'\n'}
                {`│   │   └── `}<span class="text-syn-type">{`${iconChar('\ue628')} ChooseLivePreview.tsx`}</span>{'\n'}
                {`│   ├── `}<span class="text-syn-type">{`${iconChar('\ue60b')} package.json`}</span>{'\n'}
                {`│   └── `}<span class="text-ink">{`${iconChar('\ue609')} DESIGN.md`}</span>{'\n'}
                {`├── `}<span class="text-syn-string">{`${iconChar('\ue606')} build.py`}</span>{'\n'}
                {`├── `}<span class="text-muted">{`${iconChar('\uf15c')} OFL.txt`}</span>{'\n'}
                {`└── `}<span class="text-muted">{`${iconChar('\uf023')} uv.lock`}</span>
              </pre>
              )}
            </TerminalPane>

            <div class="flex flex-col gap-5 sm:gap-6">
              <TerminalPane title="nvim — statusline">
                {(iconChar) => (
                <div class="card-px flex items-center py-4">
                  <div
                    class="flex w-full min-w-max items-center justify-between gap-4 whitespace-pre rounded-xs bg-bg font-mono icon-demo-code leading-snug"
                    style={TERM_FONT_STYLE}
                  >
                    <span class="inline-flex items-center">
                      <span class="bg-cta-bg font-semibold text-cta-ink">{` ${iconChar('\ue6ae')} NORMAL `}</span>
                      <span class="bg-surface-elevated text-cta-bg">{iconChar('\ue0b0')}</span>
                      <span class="bg-surface-elevated text-ink">{` ${iconChar('\ue0a0')} variable `}</span>
                      <span class="bg-surface-elevated text-syn-string">{`${iconChar('\uf00c')} 0 `}</span>
                      <span class="bg-surface-elevated text-syn-type">{`${iconChar('\uea6c')} 1 `}</span>
                      <span class="bg-bg text-surface-elevated">{iconChar('\ue0b0')}</span>
                      <span class="bg-bg text-muted">{` ${iconChar('\ue628')} App.tsx `}</span>
                    </span>
                    <span class="inline-flex items-center text-subtle">
                      <span class="hidden xl:inline">{' utf-8 │ lf │ '}</span>
                      <span class="text-syn-func">{`${iconChar('\ue628')} tsx`}</span>
                      <span class="bg-surface-elevated text-ink ml-2 px-2 font-medium">{'42:18'}</span>
                    </span>
                  </div>
                </div>
                )}
              </TerminalPane>

              <TerminalPane title="build — progress" class="flex-1">
                {(iconChar) => (
                <div class="flex h-full flex-col justify-center">
                  <pre
                    class="card-px m-0 whitespace-pre py-4 font-mono icon-demo-code leading-relaxed"
                    style={TERM_FONT_STYLE}
                  >
                    {`┌────────────────────────────────────────────────────┐\n`}
                    {`│ `}<span class="text-syn-string">{`${iconChar('\uf00c')} Build complete`}</span>{`                            1.42s  │\n`}
                    {`├────────────────────────────────────────────────────┤\n`}
                    {`│ Latin   ██████████████████████████████████   100%  │\n`}
                    {`│ CJK CN  ███████████████████████████░░░░░░░    80%  │\n`}
                    {`│ Nerd    ██████████████████████████████████   100%  │\n`}
                    {`│ WASM    ██████████████████████████████████   100%  │\n`}
                    {`├────────────────────────────────────────────────────┤\n`}
                    {`│ Output  25 routes · 0 errors · 18.4 MB             │\n`}
                    {`└────────────────────────────────────────────────────┘`}
                  </pre>
                </div>
                )}
              </TerminalPane>
            </div>
          </div>
        </div>

        {/* Variant comparison (NF / NF Mono / NF Propo) — real width comparison visible; exact units & full breakdown collapsible */}
        <div class="space-y-4">
          <div class="text-rail-x flex items-center justify-between gap-3">
            <h3 class="m-0 min-w-0 font-mono text-lg font-bold text-ink">
              <TypewriterText text={t('icons.variantsTitle')} speed={TYPEWRITER_SPEED.title} caret />
            </h3>
            <button
              type="button"
              aria-expanded={detailsOpen() ? 'true' : 'false'}
              onClick={() => setDetailsOpen((v) => !v)}
              class="inline-flex shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-full border border-border bg-surface px-2.5 py-1 font-mono text-xs text-muted transition-colors hover:(border-border-strong text-ink) sm:(gap-1.5 px-3 py-1.5)"
            >
              <span>{detailsOpen() ? t('icons.detailsHide') : t('icons.detailsToggle')}</span>
              <span
                class={['i-lucide-chevron-down text-sm transition-transform', { 'rotate-180': detailsOpen() }]}
              />
            </button>
          </div>

          <div class="specimen-card divide-y divide-border overflow-hidden">
            <For each={VARIANT_ROWS}>
              {(row) => (
                <div class={[row.inviewClass, 'card-px space-y-4 py-5']}>
                  <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div class="min-w-0 space-y-0.5">
                      <h4 class={['m-0 font-mono text-base font-bold tracking-tight', row.headingClass]}>
                        {row.label}
                      </h4>
                      <p class="m-0 font-mono text-xs text-muted">
                        {detailsOpen() ? descFor(row.id) : shortDescFor(row.id)}
                      </p>
                    </div>
                    {/* Real rendered inline width specimen comparing actual NF / NF Mono / NF Propo glyph widths */}
                    <div
                      class="overflow-x-auto whitespace-pre rounded-sm bg-bg/70 px-3.5 py-2 font-mono text-[clamp(11px,3.1vw,15px)] leading-snug text-ink"
                      style={{
                        '--ff': row.inlineFontFamily,
                        'font-feature-settings': 'normal',
                        'font-variation-settings': 'normal',
                      }}
                    >
                      {' src   dialog.tsx   variable   core'}
                    </div>
                  </div>

                  <Show when={detailsOpen()}>
                    <div class="grid grid-cols-3 gap-x-4 gap-y-6 border-t border-border pt-5 [--nf-px:clamp(48px,11vw,76px)] md:gap-x-5 lg:grid-cols-6 lg:[--nf-px:62px]">
                      <For each={NERD_FONT_ICON_SAMPLES}>
                        {(item) => (
                          <figure class="m-0 space-y-2">
                            <div class="relative flex h-[calc(var(--nf-px)+18px)] w-full items-end justify-start border-b border-border-strong">
                              <div
                                class={['absolute bottom-0 left-0 flex h-[calc(var(--nf-px)+10px)] items-end justify-start border-x border-dashed', row.borderClass]}
                              >
                                <span
                                  aria-hidden="true"
                                  class="relative z-10 inline-block leading-none text-ink select-none"
                                  style={{
                                    '--ff': row.fontFamily,
                                    'font-size': 'var(--nf-px)',
                                    'font-feature-settings': 'normal',
                                    'font-variation-settings': 'normal',
                                  }}
                                >
                                  {item.glyph}
                                </span>
                              </div>
                            </div>

                            <div
                              class="relative h-1.5 border-t border-border-strong"
                              style={{ width: 'var(--nf-px)' }}
                            >
                              <span
                                aria-hidden="true"
                                class={['block h-1 rounded-full', row.barClass]}
                                style={{
                                  width: `calc(${row.barUnits(item) / 1000} * var(--nf-px))`,
                                  'margin-top': '-2px',
                                }}
                              />
                            </div>

                            <figcaption class="space-y-0.5 font-mono leading-snug">
                              <div class="truncate text-xs text-subtle">{item.name}</div>
                              <div class="text-xs tabular-nums text-ink">
                                {row.advanceUnits(item)} <span class="text-muted">u</span>
                              </div>
                            </figcaption>
                          </figure>
                        )}
                      </For>
                    </div>
                  </Show>
                </div>
              )}
            </For>
          </div>
        </div>
      </div>
    </section>
  )
}
