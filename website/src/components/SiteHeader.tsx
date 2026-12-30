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
    'text-xs font-mono text-muted transition-colors hover:text-ink whitespace-nowrap'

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
    <header class="sticky top-0 z-40 h-$header-height w-full border-b border-border bg-bg/84 backdrop-blur-md">
      <div class="mx-auto flex h-full w-full max-w-[1160px] items-center justify-between gap-2 px-3 sm:gap-3 sm:px-6 lg:px-8 xl:px-12">
        <a
          href={homePath()}
          class="inline-flex shrink-0 items-center gap-1.5 font-mono text-sm font-semibold text-ink sm:gap-2.5 sm:text-base"
        >
          <span
            aria-hidden="true"
            class="inline-flex size-6 items-center justify-center rounded-sm border border-border bg-surface-elevated font-mono text-sm font-bold leading-none text-accent-ink sm:size-7 sm:text-base"
          >
            $
          </span>
          <span>Maple Mono</span>
        </a>

        <nav aria-label="Primary" class="hidden min-w-0 items-center gap-3 lg:flex xl:gap-4 2xl:gap-5">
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
          <span aria-hidden="true" class="h-3.5 w-px shrink-0 bg-border-strong" />
          <a
            href={playgroundPath()}
            aria-current={props.isPlayground ? 'page' : undefined}
            class={[
              'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-xs whitespace-nowrap transition-colors xl:px-3',
              props.isPlayground
                ? 'border-accent/45 bg-accent-soft font-semibold text-accent-ink'
                : 'border-border bg-surface/75 text-ink/90 hover:(border-border-strong bg-surface text-ink)',
            ]}
          >
            <span class="i-lucide-sliders-horizontal text-xs" />
            <span>{t('nav.playground')}</span>
          </a>
        </nav>

        <div class="flex shrink-0 items-center gap-1 sm:gap-2.5 xl:gap-3">
          {/* Inline language switcher on tablet/desktop */}
          <div
            role="group"
            aria-label={t('nav.language')}
            class="hidden items-center gap-0.5 font-mono text-xs md:flex"
          >
            <For each={LOCALE_OPTIONS}>
              {(opt, idx) => (
                <>
                  {idx() > 0 && (
                    <span aria-hidden="true" class="text-[10px] text-border-strong select-none">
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
                        ? { '--ff': LOCALE_FONT_FAMILY[opt.code] }
                        : undefined
                    }
                    class={[
                      'relative inline-flex h-6 items-center justify-center px-1 leading-none transition-colors',
                      locale() === opt.code
                        ? 'font-semibold text-accent-ink'
                        : 'text-muted hover:text-ink',
                    ]}
                  >
                    {opt.short}
                    {locale() === opt.code && (
                      <span
                        aria-hidden="true"
                        class="absolute inset-x-0.5 bottom-0 h-[1.5px] rounded-full bg-accent"
                      />
                    )}
                  </a>
                </>
              )}
            </For>
          </div>

          <button
            type="button"
            aria-label={t('nav.toggleTheme')}
            onClick={props.toggleTheme}
            class="hidden size-8 cursor-pointer items-center justify-center rounded-full border border-transparent text-muted transition-colors hover:(border-border bg-surface text-ink) lg:inline-flex"
          >
            <span
              class={props.theme === 'dark' ? 'i-lucide-sun block text-base' : 'i-lucide-moon block text-base'}
            />
          </button>

          <a
            href="https://github.com/subframe7536/maple-font"
            target="_blank"
            rel="noreferrer"
            aria-label={t('nav.github')}
            class="max-[374px]:hidden inline-flex size-7 shrink-0 items-center justify-center gap-1.5 rounded-full border border-transparent font-mono text-sm text-muted transition-colors hover:(border-border bg-surface text-ink) sm:size-8 2xl:(size-auto rounded-none border-none px-0 hover:bg-transparent)"
          >
            <svg aria-hidden="true" viewBox="0 0 24 24" class="text-sm size-[1em] shrink-0 fill-current sm:text-base">
              <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
            </svg>
            <span class="hidden 2xl:inline">{t('nav.github')}</span>
          </a>

          <a
            href={choosePath()}
            class="pill-primary h-7 shrink-0 px-2.5 text-xs whitespace-nowrap sm:h-8 sm:px-3.5"
          >
            {t('nav.getFont')}
          </a>

          {/* Mobile navigation & language drawer */}
          <DialogRoot open={menuOpen()} onOpenChange={setMenuOpen}>
            <DialogTrigger
              aria-label={t('nav.menu')}
              class="inline-flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-full border border-transparent text-ink transition-colors hover:(border-border bg-surface) sm:size-8 lg:hidden"
            >
              <span class="i-lucide-menu block text-sm sm:text-base" />
            </DialogTrigger>
            <DialogContent title="Maple Mono" size="menu">
              <div class="space-y-5">
                <nav aria-label={t('nav.menu')} class="space-y-2.5">
                  <p class="m-0 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
                    {t('nav.jump')}
                  </p>
                  <div class="grid grid-cols-2 gap-1.5">
                    <For each={navItems()}>
                      {(item) => (
                        <a
                          href={item.href}
                          onClick={() => setMenuOpen(false)}
                          class="flex items-center justify-between rounded-sm border border-border bg-surface/55 px-3 py-2 font-mono text-xs text-ink transition-colors hover:bg-surface"
                        >
                          <span class="truncate">{item.label}</span>
                          <span class="i-lucide-arrow-right shrink-0 text-xs text-subtle" />
                        </a>
                      )}
                    </For>
                  </div>
                  <a
                    href={playgroundPath()}
                    aria-current={props.isPlayground ? 'page' : undefined}
                    onClick={() => setMenuOpen(false)}
                    class={[
                      'flex items-center justify-between rounded-sm border px-3 py-2.5 font-mono text-sm transition-colors',
                      props.isPlayground
                        ? 'border-accent/45 bg-accent-soft font-semibold text-accent-ink'
                        : 'border-border bg-surface/55 text-ink hover:bg-surface',
                    ]}
                  >
                    <span class="inline-flex items-center gap-2">
                      <span class="i-lucide-sliders-horizontal text-sm" />
                      <span>{t('nav.playground')}</span>
                    </span>
                    <span
                      class={[
                        'i-lucide-arrow-right text-sm',
                        props.isPlayground ? 'text-accent-ink/70' : 'text-subtle',
                      ]}
                    />
                  </a>
                  <a
                    href="https://github.com/subframe7536/maple-font"
                    target="_blank"
                    rel="noreferrer"
                    class="hidden items-center justify-between rounded-sm border border-border bg-surface/55 px-3 py-2.5 font-mono text-sm text-ink transition-colors hover:bg-surface max-[374px]:flex"
                  >
                    <span class="inline-flex items-center gap-2">
                      <svg aria-hidden="true" viewBox="0 0 24 24" class="text-base size-[1em] shrink-0 fill-current">
                        <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
                      </svg>
                      <span>{t('nav.github')}</span>
                    </span>
                    <span class="i-lucide-arrow-up-right text-sm text-subtle" />
                  </a>
                </nav>

                <div class="space-y-2">
                  <p class="m-0 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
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
                              ? { '--ff': LOCALE_FONT_FAMILY[opt.code] }
                              : undefined
                          }
                          class={[
                            'rounded-sm border px-3 py-2 text-center font-mono text-xs transition-colors last:odd:col-span-2',
                            locale() === opt.code
                              ? 'border-accent/45 bg-accent-soft font-semibold text-accent-ink'
                              : 'border-border bg-surface/55 text-muted hover:text-ink',
                          ]}
                        >
                          {opt.label}
                        </a>
                      )}
                    </For>
                  </div>
                </div>
                <div class="space-y-2">
                  <p class="m-0 font-mono text-xs font-medium uppercase tracking-wider text-subtle">
                    {t('nav.theme')}
                  </p>
                  <div class="grid grid-cols-2 gap-1.5">
                    <button
                      type="button"
                      aria-pressed={props.theme === 'light' ? 'true' : 'false'}
                      onClick={() => {
                        if (props.theme !== 'light') props.toggleTheme()
                      }}
                      class={[
                        'inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-sm border px-3 py-2 font-mono text-xs transition-colors',
                        props.theme === 'light'
                          ? 'border-accent/45 bg-accent-soft font-semibold text-accent-ink'
                          : 'border-border bg-surface/55 text-muted hover:text-ink',
                      ]}
                    >
                      <span class="i-lucide-sun text-sm" />
                      <span>{t('nav.themeLight')}</span>
                    </button>
                    <button
                      type="button"
                      aria-pressed={props.theme === 'dark' ? 'true' : 'false'}
                      onClick={() => {
                        if (props.theme !== 'dark') props.toggleTheme()
                      }}
                      class={[
                        'inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-sm border px-3 py-2 font-mono text-xs transition-colors',
                        props.theme === 'dark'
                          ? 'border-accent/45 bg-accent-soft font-semibold text-accent-ink'
                          : 'border-border bg-surface/55 text-muted hover:text-ink',
                      ]}
                    >
                      <span class="i-lucide-moon text-sm" />
                      <span>{t('nav.themeDark')}</span>
                    </button>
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
