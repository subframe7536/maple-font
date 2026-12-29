import type { JSX } from '@solidjs/web'
import { useLocation } from '@solidjs/router'
import { For, createMemo, createSignal } from 'solid-js'

import type { Theme } from '../hooks/use-theme.tsx'
import {
  buildChoosePath,
  buildHomePath,
  buildLocalePath,
  buildPlaygroundPath,
  LOCALE_OPTIONS,
  useI18n,
} from '../i18n'
import { saveLocalePreference } from '../lib/locale-pref'
import { DialogContent, DialogRoot, DialogTrigger } from './ui'

interface SiteHeaderProps {
  theme: Theme
  toggleTheme: () => void
  isPlayground?: boolean
  isSubpage?: boolean
}

const LOCALE_FONT_FAMILY: Record<string, string> = {
  'zh-CN': '"Maple Mono VF", "Maple Mono CJK CN", monospace',
  'zh-TW': '"Maple Mono VF", "Maple Mono CJK TC", monospace',
  ja: '"Maple Mono VF", "Maple Mono CJK JP", monospace',
  ko: '"Maple Mono VF", "Maple Mono CJK KR", monospace',
}

export function SiteHeader(props: SiteHeaderProps): JSX.Element {
  const { locale, t } = useI18n()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = createSignal(false)

  const homePath = () => buildHomePath(locale())
  const choosePath = () => buildChoosePath(locale())
  const playgroundPath = () => buildPlaygroundPath(locale())
  const onSubpage = () => Boolean(props.isPlayground || props.isSubpage)

  const navLinkClass =
    'text-[13px] font-mono text-[var(--muted)] transition-colors hover:text-[var(--ink)] whitespace-nowrap'

  const navItems = createMemo(() => [
    { href: onSubpage() ? `${homePath()}#in-action` : '#in-action', label: t('nav.inAction'), active: false },
    { href: onSubpage() ? `${homePath()}#design` : '#design', label: t('nav.design'), active: false },
    {
      href: onSubpage() ? `${homePath()}#arrows` : '#arrows',
      label: t('nav.arrows'),
      active: false,
    },
    {
      href: onSubpage() ? `${homePath()}#compare` : '#compare',
      label: t('nav.compare'),
      active: false,
    },
  ])

  return (
    <header class="sticky top-0 z-40 h-[var(--header-height)] w-full border-b border-[var(--border)] bg-[var(--bg)]/84 backdrop-blur-md">
      <div class="section-shell flex h-full items-center justify-between gap-3">
        <a
          href={homePath()}
          class="inline-flex shrink-0 items-center gap-2 font-mono text-[14px] font-semibold tracking-[-0.02em] text-[var(--ink)] sm:gap-2.5"
        >
          <span
            aria-hidden="true"
            class="inline-flex size-6 items-center justify-center rounded-sm border border-[var(--border)] bg-[var(--surface-elevated)] font-mono text-[13px] font-bold leading-none text-[var(--accent)]"
          >
            $
          </span>
          <span>Maple Mono</span>
        </a>

        <nav aria-label="Primary" class="hidden items-center gap-4 lg:flex xl:gap-6">
          <For each={navItems()}>
            {(item) => (
              <a
                href={item.href}
                class={navLinkClass}
              >
                {item.label}
              </a>
            )}
          </For>
          <span aria-hidden="true" class="h-3.5 w-px bg-[var(--border-strong)]" />
          <a
            href={playgroundPath()}
            aria-current={props.isPlayground ? 'page' : undefined}
            class={[
              'inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[12.5px] whitespace-nowrap transition-colors',
              props.isPlayground
                ? 'border-[var(--accent)]/45 bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                : 'border-[var(--border)] bg-[var(--surface)]/75 text-[var(--ink)]/90 hover:(border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)])',
            ]}
          >
            <span class="i-lucide-sliders-horizontal text-[12.5px]" />
            <span>{t('nav.playground')}</span>
          </a>
        </nav>

        <div class="flex shrink-0 items-center gap-2 sm:gap-3.5">
          {/* Inline language switcher on tablet/desktop */}
          <div
            role="group"
            aria-label={t('nav.language')}
            class="hidden items-center gap-0.5 rounded-full border border-[var(--border)] bg-[var(--surface)]/70 px-1.5 py-0.5 font-mono text-[11px] md:flex"
          >
            <For each={LOCALE_OPTIONS}>
              {(opt, idx) => (
                <>
                  {idx() > 0 && (
                    <span aria-hidden="true" class="text-[var(--subtle)]/60 select-none">
                      /
                    </span>
                  )}
                  <a
                    href={`${buildLocalePath(opt.code, location.pathname)}${location.search}`}
                    title={opt.label}
                    lang={opt.code}
                    aria-current={locale() === opt.code ? 'true' : undefined}
                    onClick={() => saveLocalePreference(opt.code)}
                    style={
                      LOCALE_FONT_FAMILY[opt.code]
                        ? { 'font-family': LOCALE_FONT_FAMILY[opt.code] }
                        : undefined
                    }
                    class={[
                      'rounded-full px-1.5 py-0.5 transition-colors',
                      locale() === opt.code
                        ? 'font-semibold text-[var(--ink)]'
                        : 'text-[var(--muted)] hover:text-[var(--ink)]',
                    ]}
                  >
                    {opt.short}
                  </a>
                </>
              )}
            </For>
          </div>

          <button
            type="button"
            aria-label={t('nav.toggleTheme')}
            onClick={props.toggleTheme}
            class="inline-flex size-8 cursor-pointer items-center justify-center rounded-full border border-transparent text-[var(--muted)] transition-colors hover:(border-[var(--border)] bg-[var(--surface)] text-[var(--ink)])"
          >
            <span
              class={props.theme === 'dark' ? 'i-lucide-sun text-[15px]' : 'i-lucide-moon text-[15px]'}
            />
          </button>

          <a
            href="https://github.com/subframe7536/maple-font"
            target="_blank"
            rel="noreferrer"
            aria-label={t('nav.github')}
            class="max-[374px]:hidden inline-flex size-8 shrink-0 items-center justify-center gap-1.5 rounded-full font-mono text-[13px] text-[var(--muted)] transition-colors hover:(bg-[var(--surface)] text-[var(--ink)]) xl:(size-auto rounded-none px-0 hover:bg-transparent)"
          >
            <svg aria-hidden="true" viewBox="0 0 24 24" class="size-4 shrink-0 fill-current">
              <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
            </svg>
            <span class="hidden xl:inline">{t('nav.github')}</span>
          </a>

          <a
            href={choosePath()}
            class="pill-primary h-8 shrink-0 px-3 text-[11.5px] shadow-sm whitespace-nowrap sm:px-3.5 sm:text-[12px]"
          >
            {t('nav.getFont')}
          </a>

          {/* Mobile navigation & language drawer */}
          <DialogRoot open={menuOpen()} onOpenChange={setMenuOpen}>
            <DialogTrigger
              aria-label={t('nav.menu')}
              class="inline-flex size-8 cursor-pointer items-center justify-center rounded-sm border border-[var(--border)] bg-[var(--surface)]/70 text-[var(--ink)] transition-colors hover:bg-[var(--surface)] lg:hidden"
            >
              <span class="i-lucide-menu block size-4" />
            </DialogTrigger>
            <DialogContent title="Maple Mono" size="menu">
              <div class="space-y-5">
                <nav aria-label={t('nav.menu')} class="flex flex-col gap-1">
                  <For each={navItems()}>
                    {(item) => (
                      <a
                        href={item.href}
                        onClick={() => setMenuOpen(false)}
                        class="flex items-center justify-between rounded-md px-3 py-2.5 font-mono text-[14px] text-[var(--ink)] transition-colors hover:bg-[var(--surface)]"
                      >
                        <span>{item.label}</span>
                        <span class="i-lucide-arrow-right text-[14px] text-[var(--subtle)]" />
                      </a>
                    )}
                  </For>
                  <hr aria-hidden="true" class="my-1.5 border-t border-[var(--border)]" />
                  <a
                    href={playgroundPath()}
                    aria-current={props.isPlayground ? 'page' : undefined}
                    onClick={() => setMenuOpen(false)}
                    class={[
                      'mt-1 flex items-center justify-between rounded-md border px-3 py-2.5 font-mono text-[14px] transition-colors',
                      props.isPlayground
                        ? 'border-[var(--accent)]/45 bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                        : 'border-[var(--border)] bg-[var(--surface)]/65 text-[var(--ink)] hover:bg-[var(--surface)]',
                    ]}
                  >
                    <span class="inline-flex items-center gap-2">
                      <span class="i-lucide-sliders-horizontal text-[14px]" />
                      <span>{t('nav.playground')}</span>
                    </span>
                    <span class="i-lucide-arrow-right text-[14px] text-[var(--subtle)]" />
                  </a>
                  <a
                    href="https://github.com/subframe7536/maple-font"
                    target="_blank"
                    rel="noreferrer"
                    class="hidden items-center justify-between rounded-md px-3 py-2.5 font-mono text-[14px] hover:bg-[var(--surface)] max-[374px]:flex"
                  >
                    <span class="inline-flex items-center gap-2">
                      <svg aria-hidden="true" viewBox="0 0 24 24" class="size-4 shrink-0 fill-current">
                        <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
                      </svg>
                      <span>{t('nav.github')}</span>
                    </span>
                  </a>
                </nav>

                <div class="space-y-2">
                  <p class="px-1 font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-[var(--subtle)]">
                    {t('nav.language')}
                  </p>
                  <div class="grid grid-cols-2 gap-1.5">
                    <For each={LOCALE_OPTIONS}>
                      {(opt) => (
                        <a
                          href={`${buildLocalePath(opt.code, location.pathname)}${location.search}`}
                          lang={opt.code}
                          aria-current={locale() === opt.code ? 'true' : undefined}
                          onClick={() => {
                            saveLocalePreference(opt.code)
                            setMenuOpen(false)
                          }}
                          style={
                            LOCALE_FONT_FAMILY[opt.code]
                              ? { 'font-family': LOCALE_FONT_FAMILY[opt.code] }
                              : undefined
                          }
                          class={[
                            'rounded-sm border px-3 py-2 text-center font-mono text-[12px] transition-colors',
                            locale() === opt.code
                              ? 'border-[var(--accent)]/60 bg-[var(--accent-soft)] font-semibold text-[var(--accent)]'
                              : 'border-[var(--border)] bg-[var(--surface)]/70 text-[var(--muted)] hover:text-[var(--ink)]',
                          ]}
                        >
                          {opt.label}
                        </a>
                      )}
                    </For>
                  </div>
                </div>
              </div>
            </DialogContent>
          </DialogRoot>
        </div>
      </div>
    </header>
  )
}
