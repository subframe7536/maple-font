import type { JSX } from '@solidjs/web'
import { For } from 'solid-js'

import { useI18n } from '../i18n'
import { TYPEWRITER_SPEED, TypewriterText } from './TypewriterText'
import { SectionHeader } from './ui'

type TermIconKind = 'text' | 'python' | 'markdown' | 'folder' | 'scripts' | 'lock'

interface TerminalRow {
  perms: string
  size: string
  date: string
  icon: TermIconKind
  name: string
  isDir?: boolean
}

// Body listing copied from the user's terminal screenshot with duplicate README_* entries removed
const TERMINAL_ROWS: readonly TerminalRow[] = [
  { perms: '.rw-r--r--', size: '4.3 KB', date: '2025-01-23 20:04:25', icon: 'text', name: 'OFL.txt' },
  { perms: '.rw-r--r--', size: '2.0 KB', date: '2026-12-23 21:12:05', icon: 'python', name: 'pyproject.toml' },
  { perms: '.rw-r--r--', size: '11 KB', date: '2026-11-14 11:33:58', icon: 'markdown', name: 'README.md' },
  { perms: '.rw-r--r--', size: '4.7 KB', date: '2026-12-23 21:12:05', icon: 'python', name: 'requirements.txt' },
  { perms: 'drwxr-xr-x', size: '352 B', date: '2026-08-09 23:37:16', icon: 'folder', name: 'resources', isDir: true },
  { perms: 'drwxr-xr-x', size: '480 B', date: '2026-12-25 18:40:49', icon: 'scripts', name: 'scripts', isDir: true },
  { perms: 'drwxr-xr-x', size: '832 B', date: '2026-12-23 21:12:05', icon: 'folder', name: 'sources', isDir: true },
  { perms: '.rw-r--r--', size: '93 B', date: '2026-08-09 23:37:17', icon: 'python', name: 'task.py' },
  { perms: '.rw-r--r--', size: '5.9 KB', date: '2026-12-25 00:11:34', icon: 'markdown', name: 'todo.md' },
  { perms: '.rw-r--r--', size: '209 KB', date: '2026-12-23 21:12:05', icon: 'lock', name: 'uv.lock' },
  { perms: 'drwxr-xr-x', size: '608 B', date: '2026-12-26 00:09:21', icon: 'folder', name: 'website', isDir: true },
  { perms: 'drwxr-xr-x', size: '128 B', date: '2026-11-22 22:49:39', icon: 'folder', name: 'woff2', isDir: true },
]

const TERM_NF_GLYPHS: Record<TermIconKind, string> = {
  text: '\uf15c',
  python: '\ue606',
  markdown: '\ue609',
  folder: '\uf07b',
  scripts: '\uea85',
  lock: '\uf023',
}

interface IconSample {
  name: string
  glyph: string
  inkWidth: number
}

// Exact codepoints & ink widths from .vscode/preview/preview-nerd-fonts.html (+ terminal lock U+F023)
const ICON_SAMPLES: readonly IconSample[] = [
  { name: 'folder', glyph: '\uea83', inkWidth: 874 },
  { name: 'file-code', glyph: '\ueae9', inkWidth: 814 },
  { name: 'terminal', glyph: '\uea85', inkWidth: 874 },
  { name: 'source-control', glyph: '\uea68', inkWidth: 750 },
  { name: 'GitHub', glyph: '\uea84', inkWidth: 961 },
  { name: 'lock', glyph: '\uf023', inkWidth: 808 },
]

interface VariantRow {
  id: 'default' | 'mono' | 'propo'
  label: string
  fontFamily: string
  inlineFontFamily: string
  headingClass: string
  borderClass: string
  barClass: string
  barUnits: (item: IconSample) => number
  advanceUnits: (item: IconSample) => number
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

const EMOJI_STYLE: JSX.CSSProperties = {
  'font-family': '"Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif',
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

  const descFor = (id: VariantRow['id']) => {
    if (id === 'default') return t('icons.nfDefaultDesc')
    if (id === 'mono') return t('icons.nfMonoDesc')
    return t('icons.nfPropoDesc')
  }

  return (
    <section id="icons" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-14">
        <SectionHeader
          eyebrow={t('icons.eyebrow')}
          title={t('icons.title')}
          copy={t('icons.copy')}
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Terminal preview laid out purely with natural font character widths */}
        <div class="inview-1">
          <div class="specimen-card overflow-hidden">
            <div class="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface-elevated)]/85 px-4 py-2.5">
              <div aria-hidden="true" class="flex items-center gap-1.5">
                <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
                <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
                <span class="size-2.5 rounded-full bg-[var(--border-strong)]" />
              </div>
              <span class="font-mono text-[11px] text-[var(--subtle)]">maple-font — zsh</span>
              <span class="w-10" />
            </div>

            <pre
              class="m-0 overflow-x-auto whitespace-pre bg-transparent p-4 font-mono text-[11.5px] leading-[1.62] sm:p-7 sm:text-[14.5px]"
              style={TERM_FONT_STYLE}
            >
              {/* Starship prompt header rendered with natural monospace spaces */}
              <span class="font-semibold text-[var(--syn-type)]">subf</span>
              <span class="text-[var(--muted)]">{' in '}</span>
              <span class="font-semibold text-[var(--syn-func)]">{'\uf07b maple-font'}</span>
              <span class="text-[var(--muted)]">{' on '}</span>
              <span class="font-semibold text-[var(--syn-string)]">{'\uea68 variable'}</span>
              <span class="text-[var(--muted)]">{' is '}</span>
              <span aria-hidden="true" style={EMOJI_STYLE}>{'📦 '}</span>
              <span class="font-semibold text-[var(--accent)]">v8.0</span>
              <span class="text-[var(--muted)]">{' via '}</span>
              <span aria-hidden="true" style={EMOJI_STYLE}>{'🐍 '}</span>
              <span class="font-semibold text-[var(--syn-type)]">v3.13.18 (maple-font)</span>
              {'\n'}
              <span class="font-bold text-[var(--syn-string)]">&gt;</span>
              <span class="text-[var(--syn-string)]">{' ll'}</span>
              {'\n\n'}
              {/* File listing body aligned purely with padded monospace spaces */}
              <For each={TERMINAL_ROWS}>
                {(row, idx) => (
                  <>
                    <For each={Array.from(row.perms)}>
                      {(ch) => <span class={permCharClass(ch)}>{ch}</span>}
                    </For>
                    <span class="text-[var(--syn-type)]">{` ${row.size.padStart(6, ' ')}`}</span>
                    <span class="text-[var(--syn-string)]">{` ${row.date}`}</span>
                    <span
                      class={
                        row.isDir
                          ? 'font-semibold text-[var(--syn-func)]'
                          : 'text-[var(--ink)]'
                      }
                    >
                      {` ${TERM_NF_GLYPHS[row.icon]} ${row.name}`}
                    </span>
                    {idx() < TERMINAL_ROWS.length - 1 ? '\n' : ''}
                  </>
                )}
              </For>
            </pre>
          </div>
        </div>

        {/* Variant comparison using genuine NF subset fonts & natural inline flow */}
        <div class="space-y-5">
          <h3 class="font-mono text-[17px] font-bold text-[var(--ink)]">
            <TypewriterText text={t('icons.variantsTitle')} speed={TYPEWRITER_SPEED.title} caret />
          </h3>

          <div class="specimen-card divide-y divide-[var(--border)] overflow-hidden">
            <For each={VARIANT_ROWS}>
              {(row) => (
                <div class={`${row.inviewClass} space-y-5 p-5 sm:space-y-6 sm:p-8`}>
                  <div class="flex flex-wrap items-baseline justify-between gap-2 sm:gap-3">
                    <h4 class={`m-0 font-mono text-[20px] font-bold tracking-[-0.02em] sm:text-[22px] ${row.headingClass}`}>
                      {row.label}
                    </h4>
                    <p class="m-0 font-mono text-[12px] font-light text-[var(--muted)]">
                      {descFor(row.id)}
                    </p>
                  </div>

                  {/* Natural font-width inline specimen using the exact NF variant font */}
                  <div
                    class="flex flex-wrap gap-x-4 gap-y-1 rounded-[10px] border border-[var(--border)] bg-[var(--bg)]/65 px-3.5 py-2.5 text-[13px] leading-[1.6] text-[var(--ink)] sm:px-4 sm:text-[15px]"
                    style={{
                      'font-family': row.inlineFontFamily,
                      'font-feature-settings': 'normal',
                      'font-variation-settings': 'normal',
                    }}
                  >
                    <span class="whitespace-nowrap">{'\uea83 maple-font'}</span>
                    <span class="whitespace-nowrap">{'\ueae9 index.ts'}</span>
                    <span class="whitespace-nowrap">{'\uea85 zsh'}</span>
                    <span class="whitespace-nowrap">{'\uea68 variable'}</span>
                    <span class="whitespace-nowrap">{'\uea84 GitHub'}</span>
                    <span class="whitespace-nowrap">{'\uf023 uv.lock'}</span>
                  </div>

                  <div class="grid grid-cols-3 gap-x-4 gap-y-6 [--nf-px:clamp(54px,11vw,76px)] md:gap-x-5 lg:grid-cols-6 lg:[--nf-px:62px]">
                    <For each={ICON_SAMPLES}>
                      {(item) => (
                        <figure class="m-0 space-y-2">
                          {/* Exact .vscode/preview/preview-nerd-fonts.html geometry scaled responsively with --nf-px */}
                          <div class="relative flex h-[calc(var(--nf-px)+18px)] w-full items-end justify-start border-b border-[var(--border-strong)]">
                            <div
                              class={`absolute bottom-0 left-0 flex h-[calc(var(--nf-px)+10px)] items-end justify-start border-x border-dashed ${row.borderClass}`}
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

                          {/* Ink width meter scaled 1:1 with the em-square (1000u) */}
                          <div
                            class="relative h-1.5 border-t border-[var(--border-strong)]"
                            style={{ width: 'var(--nf-px)' }}
                          >
                            <span
                              aria-hidden="true"
                              class={`block h-1 rounded-full ${row.barClass}`}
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
                </div>
              )}
            </For>
          </div>
        </div>
      </div>
    </section>
  )
}
