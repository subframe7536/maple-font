import { Accordion } from 'brace-ui/accordion'
import type { JSX } from '@solidjs/web'
import { For, Show, createMemo } from 'solid-js'

import { buildChoosePath, buildPlaygroundPath, useI18n } from '../i18n'
import { SectionHeader } from './ui'

const GITHUB_BUILD_DOCS_URL =
  'https://github.com/subframe7536/maple-font/blob/variable/documentation/cli.md'

interface FaqEntry {
  id: string
  q: string
  a: string
  inlineLinkTerm?: string
  inlineLinkHref?: string
  linkHref?: string
  linkLabel?: string
  external?: boolean
}

function renderAnswerWithLink(text: string, term?: string, href?: string): JSX.Element {
  if (!term || !href) return <>{text}</>
  const idx = text.indexOf(term)
  if (idx < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, idx)}
      <a
        href={href}
        class="font-medium text-[var(--accent-ink)] underline decoration-[var(--accent)]/50 underline-offset-4 transition-colors hover:decoration-[var(--accent)]"
      >
        {term}
      </a>
      {text.slice(idx + term.length)}
    </>
  )
}

export function FaqSection(): JSX.Element {
  const { locale, t } = useI18n()

  const items = createMemo<FaqEntry[]>(() => [
    { id: 'q0', q: t('faq.items.0.q') ?? '', a: t('faq.items.0.a') ?? '' },
    { id: 'q1', q: t('faq.items.1.q') ?? '', a: t('faq.items.1.a') ?? '' },
    {
      id: 'q2',
      q: t('faq.items.2.q') ?? '',
      a: t('faq.items.2.a') ?? '',
      linkHref: buildChoosePath(locale()),
      linkLabel: t('faq.chooseLinkLabel'),
    },
    { id: 'q3', q: t('faq.items.3.q') ?? '', a: t('faq.items.3.a') ?? '' },
    { id: 'q4', q: t('faq.items.4.q') ?? '', a: t('faq.items.4.a') ?? '' },
    { id: 'q5', q: t('faq.items.5.q') ?? '', a: t('faq.items.5.a') ?? '' },
    { id: 'q6', q: t('faq.items.6.q') ?? '', a: t('faq.items.6.a') ?? '' },
    { id: 'q7', q: t('faq.items.7.q') ?? '', a: t('faq.items.7.a') ?? '' },
    { id: 'q8', q: t('faq.items.8.q') ?? '', a: t('faq.items.8.a') ?? '' },
    {
      id: 'q9',
      q: t('faq.items.9.q') ?? '',
      a: t('faq.items.9.a') ?? '',
      inlineLinkTerm: t('nav.playground'),
      inlineLinkHref: buildPlaygroundPath(locale()),
      linkHref: GITHUB_BUILD_DOCS_URL,
      linkLabel: t('faq.buildDocsLabel'),
      external: true,
    },
  ])

  const faqJsonLd = createMemo(() =>
    JSON.stringify({
      '@context': 'https://schema.org',
      '@type': 'FAQPage',
      mainEntity: items().map((item) => ({
        '@type': 'Question',
        name: item.q,
        acceptedAnswer: {
          '@type': 'Answer',
          text: item.a,
        },
      })),
    }),
  )

  return (
    <section id="faq" class="editorial-section">
      <script type="application/ld+json" innerHTML={faqJsonLd()} />
      <div class="section-shell space-y-10">
        <SectionHeader
          eyebrow={t('faq.eyebrow')}
          title={t('faq.title')}
          copy={t('faq.copy')}
          copyClass="max-w-[56ch]"
        />

        <Accordion.Root
          defaultValue={['q0']}
          class="inview-1 specimen-card w-full divide-y divide-[var(--border)] overflow-hidden"
        >
          <For each={items()}>
            {(item) => (
              <Accordion.Item value={item.id} class="px-6">
                <Accordion.Header class="m-0">
                  <Accordion.Trigger class="group flex w-full cursor-pointer items-center justify-between gap-4 rounded-xs py-5 text-left font-mono text-sm font-medium text-[var(--ink)] outline-none select-none transition-colors hover:text-[var(--accent-ink)] focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2)">
                    <span>{item.q}</span>
                    <span class="i-lucide-plus size-4 shrink-0 text-[var(--muted)] transition-transform duration-180 group-data-[panel-open]:(rotate-45 text-[var(--accent-ink)])" />
                  </Accordion.Trigger>
                </Accordion.Header>
                <Accordion.Panel class="h-[var(--accordion-panel-height)] overflow-hidden transition-[height] duration-180 ease-out data-[starting-style]:h-0 data-[ending-style]:h-0">
                  <div class="space-y-3 pb-5">
                    <p class="font-mono text-sm font-light leading-relaxed text-[var(--muted)]">
                      {renderAnswerWithLink(item.a, item.inlineLinkTerm, item.inlineLinkHref)}
                    </p>
                    <Show when={item.linkHref && item.linkLabel}>
                      <a
                        href={item.linkHref}
                        target={item.external ? '_blank' : undefined}
                        rel={item.external ? 'noreferrer' : undefined}
                        class="inline-flex items-center gap-1.5 font-mono text-xs font-medium text-[var(--accent-ink)] underline decoration-[var(--accent)]/50 underline-offset-4 transition-colors hover:decoration-[var(--accent)]"
                      >
                        <span>{item.linkLabel}</span>
                        <span
                          class={
                            item.external
                              ? 'i-lucide-external-link size-3.5'
                              : 'i-lucide-arrow-right size-3.5'
                          }
                        />
                      </a>
                    </Show>
                  </div>
                </Accordion.Panel>
              </Accordion.Item>
            )}
          </For>
        </Accordion.Root>
      </div>
    </section>
  )
}
