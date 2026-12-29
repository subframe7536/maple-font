import type { JSX } from '@solidjs/web'
import { For, Show, createSignal } from 'solid-js'

import { type NerdFontIconSample, NERD_FONT_ICON_SAMPLES } from '../data/showcase'
import { useI18n } from '../i18n'
import { TYPEWRITER_SPEED, TypewriterText } from './TypewriterText'
import { SectionHeader, Switch } from './ui'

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
      <div class="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface-elevated)]/85 px-4 py-2">
        <div aria-hidden="true" class="flex items-center gap-1.5">
          <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
          <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
          <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
        </div>
        <span class="font-mono text-[11px] text-[var(--subtle)]">{props.title}</span>
        <Switch
          checked={iconsOn()}
          onCheckedChange={setIconsOn}
          ariaLabel={`${props.title}: ${t('icons.toggleIcons')}`}
        />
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
    headingClass: 'text-[var(--sage)]',
    borderClass: 'border-[var(--sage)]/70',
    barClass: 'bg-[var(--sage)]',
    barUnits: (item) => item.inkWidth,
    advanceUnits: () => 600,
    inviewClass: 'inview-1',
  },
  {
    id: 'mono',
    label: 'NF Mono',
    fontFamily: '"Maple Preview NF Mono"',
    inlineFontFamily: '"Maple Preview NF Mono", "Maple Mono VF", monospace',
    headingClass: 'text-[var(--syn-func)]',
    borderClass: 'border-[var(--syn-func)]/70',
    barClass: 'bg-[var(--syn-func)]',
    barUnits: () => 600,
    advanceUnits: () => 600,
    inviewClass: 'inview-2',
  },
  {
    id: 'propo',
    label: 'NF Propo',
    fontFamily: '"Maple Preview NF Propo"',
    inlineFontFamily: '"Maple Preview NF Propo", "Maple Mono VF", monospace',
    headingClass: 'text-[var(--syn-type)]',
    borderClass: 'border-[var(--syn-type)]/70',
    barClass: 'bg-[var(--syn-type)]',
    barUnits: (item) => item.inkWidth,
    advanceUnits: (item) => item.inkWidth,
    inviewClass: 'inview-3',
  },
]

const TERM_FONT_STYLE: JSX.CSSProperties = {
  'font-family': '"Maple Preview NF", "Maple Mono VF", monospace',
  'font-feature-settings': 'normal',
  'font-variation-settings': 'normal',
}

function permCharClass(ch: string): string {
  if (ch === 'd') return 'text-[var(--syn-func)] font-semibold'
  if (ch === 'r') return 'text-[var(--syn-type)]'
  if (ch === 'w') return 'text-[var(--syn-keyword)]'
  if (ch === 'x') return 'text-[var(--syn-string)]'
  return 'text-[var(--subtle)]'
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
      <div class="section-shell space-y-12">
        <SectionHeader
          eyebrow={t('icons.eyebrow')}
          title={t('icons.title')}
          copy={t('icons.copy')}
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Multi-window Nerd Font terminal showcase (unified 12px font size, tight gaps, no horizontal scrollbars) */}
        <div class="inview-1 space-y-6">
          {/* Row 1: Agent CLI (left) + Prompt & ls (right) */}
          <div class="grid grid-cols-1 gap-6 md:grid-cols-[minmax(0,1.18fr)_minmax(0,1fr)]">
            <TerminalPane title="maple-agent — cli">
              {(iconChar) => (
              <pre
                class="m-0 whitespace-pre p-4 font-mono text-[clamp(8.5px,3.05cqi,13px)] leading-[1.6]"
                style={TERM_FONT_STYLE}
              >
                <span class="text-[var(--subtle)]">{'╭────────────────────────────────────────────╮\n│ '}</span>
                <span class="font-semibold text-[var(--accent)]">{iconChar('\uf013')}</span>
                <span class="font-semibold text-[var(--ink)]">{' maple-agent'}</span>
                <span class="text-[var(--subtle)]">{' · '}</span>
                <span class="text-[var(--syn-string)]">{`${iconChar('\ue0a0')} variable`}</span>
                <span class="text-[var(--subtle)]">{' · '}</span>
                <span class="text-[var(--syn-func)]">{`${iconChar('\uf017')} 0.82s`}</span>
                <span class="text-[var(--subtle)]">{'       │\n╰────────────────────────────────────────────╯\n\n'}</span>
                <span class="font-bold text-[var(--accent)]">{'❯ '}</span>
                <span class="font-semibold text-[var(--ink)]">{'Tighten statusline icon spacing\n\n'}</span>
                <span class="text-[var(--syn-func)]">{`  ▸ ${iconChar('\uf15c')} Read    `}</span>
                <span class="text-[var(--muted)]">{'components/IconsSection.tsx\n'}</span>
                <span class="text-[var(--syn-type)]">{`  ▸ ${iconChar('\uf002')} Search  `}</span>
                <span class="text-[var(--muted)]">{'"statusline" (3 matches)\n'}</span>
                <span class="text-[var(--syn-keyword)]">{`  ▸ ${iconChar('\ue628')} Edit    `}</span>
                <span class="text-[var(--ink)]">{'IconsSection.tsx '}</span>
                <span class="text-[var(--syn-string)]">{'(+13 '}</span>
                <span class="text-[var(--syn-keyword)]">{'-24)'}</span>
                {'\n'}
                <span class="text-[var(--syn-string)]">{`  ▸ ${iconChar('\uf013')} Run     `}</span>
                <span class="text-[var(--muted)]">{'pnpm run typecheck && build\n\n'}</span>
                <span class="font-semibold text-[var(--syn-string)]">{`  ${iconChar('\uf00c')} Build passed`}</span>
                <span class="text-[var(--muted)]">{' · 19 routes in 1.42s\n'}</span>
                <span class="text-[var(--syn-type)]">{`  ${iconChar('\uea74')} 0 errors`}</span>
                <span class="text-[var(--subtle)]">{' · '}</span>
                <span class="text-[var(--syn-string)]">{'git diff --check clean\n\n'}</span>
                <span class="text-[var(--border-strong)]">{'──────────────────────────────────────────────\n'}</span>
                <span class="font-bold text-[var(--accent)]">{'❯ '}</span>
                <span class="text-[var(--subtle)]">{'Ask anything…                         '}</span>
                <span class="text-[var(--syn-func)]">{'/model\n'}</span>
                <span class="text-[var(--border-strong)]">{'──────────────────────────────────────────────'}</span>
              </pre>
              )}
            </TerminalPane>

            <TerminalPane title="maple-font — zsh">
              {(iconChar) => (
              <pre
                class="m-0 whitespace-pre bg-transparent p-4 font-mono text-[clamp(9px,3.3cqi,13.5px)] leading-[1.6]"
                style={TERM_FONT_STYLE}
              >
                <span class="font-semibold text-[var(--syn-type)]">subf</span>
                <span class="text-[var(--muted)]">{' in '}</span>
                <span class="font-semibold text-[var(--syn-func)]">{`${iconChar('\uf07b')} maple-font`}</span>
                <span class="text-[var(--muted)]">{' on '}</span>
                <span class="font-semibold text-[var(--syn-string)]">{`${iconChar('\uea68')} variable`}</span>
                <span class="text-[var(--muted)]">{' v8.0'}</span>
                {'\n'}
                <span class="font-bold text-[var(--syn-string)]">&gt;</span>
                <span class="text-[var(--syn-string)]">{' ll'}</span>
                {'\n\n'}
                <For each={TERMINAL_ROWS}>
                  {(row, idx) => (
                    <>
                      <For each={Array.from(row.perms)} keyed={false}>
                        {(ch) => <span class={permCharClass(ch())}>{ch()}</span>}
                      </For>
                      <span class="text-[var(--syn-type)]">{` ${row.size}`}</span>
                      <span class="text-[var(--syn-string)]">{` ${row.date}`}</span>
                      <span
                        class={
                          row.isDir
                            ? 'font-semibold text-[var(--syn-func)]'
                            : 'text-[var(--ink)]'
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
          <div class="grid grid-cols-1 gap-6 md:grid-cols-[minmax(0,0.4fr)_minmax(0,0.6fr)]">
            <TerminalPane title="tree">
              {(iconChar) => (
              <pre
                class="m-0 whitespace-pre p-4 font-mono text-[clamp(10px,3.6cqi,13.5px)] leading-[1.6]"
                style={TERM_FONT_STYLE}
              >
                <span class="font-semibold text-[var(--syn-func)]">{`${iconChar('\uf07c')} maple-font`}</span>
                {'\n'}
                {`├── `}<span class="text-[var(--syn-func)]">{`${iconChar('\uf07b')} crates`}</span>{'\n'}
                {`│   └── `}<span class="text-[var(--syn-accent)]">{`${iconChar('\ue7a8')} maple-font-core`}</span>{'\n'}
                {`├── `}<span class="text-[var(--syn-func)]">{`${iconChar('\uf07b')} website`}</span>{'\n'}
                {`│   ├── `}<span class="text-[var(--syn-type)]">{`${iconChar('\ue628')} ChooseView.tsx`}</span>{'\n'}
                {`│   ├── `}<span class="text-[var(--syn-type)]">{`${iconChar('\ue60b')} package.json`}</span>{'\n'}
                {`│   └── `}<span class="text-[var(--ink)]">{`${iconChar('\ue609')} README.md`}</span>{'\n'}
                {`├── `}<span class="text-[var(--syn-string)]">{`${iconChar('\ue606')} build.py`}</span>{'\n'}
                {`└── `}<span class="text-[var(--muted)]">{`${iconChar('\uf023')} uv.lock`}</span>
              </pre>
              )}
            </TerminalPane>

            <div class="flex flex-col gap-6">
              <TerminalPane title="nvim — statusline">
                {(iconChar) => (
                <div class="flex items-center p-4">
                  <pre
                    class="m-0 inline-flex whitespace-pre rounded-xs bg-[var(--bg)] font-mono text-[clamp(8.5px,3.35cqi,13.5px)] leading-[1.32]"
                    style={TERM_FONT_STYLE}
                  >
                    <span class="bg-[var(--accent)] font-semibold text-white">{` ${iconChar('\ue6ae')} NORMAL `}</span>
                    <span class="bg-[var(--surface-elevated)] text-[var(--accent)]">{iconChar('\ue0b0')}</span>
                    <span class="bg-[var(--surface-elevated)] text-[var(--ink)]">{` ${iconChar('\ue0a0')} variable `}</span>
                    <span class="bg-[var(--surface-elevated)] text-[var(--syn-string)]">{`${iconChar('\uf00c')} 0 `}</span>
                    <span class="bg-[var(--surface-elevated)] text-[var(--syn-type)]">{`${iconChar('\uea6c')} 1 `}</span>
                    <span class="bg-[var(--bg)] text-[var(--surface-elevated)]">{iconChar('\ue0b0')}</span>
                    <span class="bg-[var(--bg)] text-[var(--muted)]">{` ${iconChar('\ue628')} App.tsx `}</span>
                  </pre>
                </div>
                )}
              </TerminalPane>

              <TerminalPane title="build — progress" class="flex-1">
                {(iconChar) => (
                <pre
                  class="m-0 whitespace-pre p-4 font-mono text-[clamp(9px,3.5cqi,13.5px)] leading-[1.6]"
                  style={TERM_FONT_STYLE}
                >
                  {`┌─────────────────────────────────────┐\n`}
                  {`│ `}<span class="text-[var(--syn-string)]">{`${iconChar('\uf00c')} Build complete`}</span>{`             1.42s  │\n`}
                  {`├─────────────────────────────────────┤\n`}
                  {`│ Latin   ██████████████████   100%   │\n`}
                  {`│ CJK CN  ██████████████░░░░    80%   │\n`}
                  {`│ Nerd    ██████████████████   100%   │\n`}
                  {`└─────────────────────────────────────┘`}
                </pre>
                )}
              </TerminalPane>
            </div>
          </div>
        </div>

        {/* Variant comparison (NF / NF Mono / NF Propo) — real width comparison visible; exact units & full breakdown collapsible */}
        <div class="space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <h3 class="m-0 font-mono text-[17px] font-bold text-[var(--ink)]">
              <TypewriterText text={t('icons.variantsTitle')} speed={TYPEWRITER_SPEED.title} caret />
            </h3>
            <button
              type="button"
              aria-expanded={detailsOpen() ? 'true' : 'false'}
              onClick={() => setDetailsOpen((v) => !v)}
              class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 font-mono text-[11.5px] text-[var(--muted)] transition-colors hover:(border-[var(--border-strong)] text-[var(--ink)])"
            >
              <span>{detailsOpen() ? t('icons.detailsHide') : t('icons.detailsToggle')}</span>
              <span
                class={['i-lucide-chevron-down text-[13px] transition-transform', { 'rotate-180': detailsOpen() }]}
              />
            </button>
          </div>

          <div class="specimen-card divide-y divide-[var(--border)] overflow-hidden">
            <For each={VARIANT_ROWS}>
              {(row) => (
                <div class={[row.inviewClass, 'space-y-4 p-5 sm:px-7 sm:py-5']}>
                  <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div class="min-w-0 space-y-0.5">
                      <h4 class={['m-0 font-mono text-[16px] font-bold tracking-[-0.02em]', row.headingClass]}>
                        {row.label}
                      </h4>
                      <p class="m-0 font-mono text-[12px] text-[var(--muted)]">
                        {detailsOpen() ? descFor(row.id) : shortDescFor(row.id)}
                      </p>
                    </div>
                    {/* Real rendered inline width specimen comparing actual NF / NF Mono / NF Propo glyph widths */}
                    <div
                      class="overflow-x-auto whitespace-pre rounded-sm bg-[var(--bg)]/70 px-3.5 py-2 font-mono text-[clamp(11px,3.1vw,15px)] leading-[1.4] text-[var(--ink)]"
                      style={{
                        'font-family': row.inlineFontFamily,
                        'font-feature-settings': 'normal',
                        'font-variation-settings': 'normal',
                      }}
                    >
                      {' src   dialog.tsx   variable   core'}
                    </div>
                  </div>

                  <Show when={detailsOpen()}>
                    <div class="grid grid-cols-3 gap-x-4 gap-y-6 border-t border-[var(--border)] pt-5 [--nf-px:clamp(54px,11vw,76px)] md:gap-x-5 lg:grid-cols-6 lg:[--nf-px:62px]">
                      <For each={NERD_FONT_ICON_SAMPLES}>
                        {(item) => (
                          <figure class="m-0 space-y-2">
                            <div class="relative flex h-[calc(var(--nf-px)+18px)] w-full items-end justify-start border-b border-[var(--border-strong)]">
                              <div
                                class={['absolute bottom-0 left-0 flex h-[calc(var(--nf-px)+10px)] items-end justify-start border-x border-dashed', row.borderClass]}
                              >
                                <span
                                  aria-hidden="true"
                                  class="relative z-10 inline-block leading-none text-[var(--ink)] select-none"
                                  style={{
                                    'font-family': row.fontFamily,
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
                              class="relative h-1.5 border-t border-[var(--border-strong)]"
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

                            <figcaption class="space-y-0.5 font-mono leading-[1.35]">
                              <div class="truncate text-[11.5px] text-[var(--subtle)]">{item.name}</div>
                              <div class="text-[12px] tabular-nums text-[var(--ink)]">
                                {row.advanceUnits(item)} <span class="text-[var(--muted)]">u</span>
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
