import { Carousel } from 'brace-ui/carousel'
import type { JSX } from '@solidjs/web'
import { For, createMemo } from 'solid-js'

import { useI18n } from '../i18n'
import { SectionHeader } from './ui'

export function TestimonialsSection(): JSX.Element {
  const { t } = useI18n()

  const items = createMemo(() => [
    {
      content: t('testimonials.items.0.content'),
      author: t('testimonials.items.0.author'),
      platform: t('testimonials.items.0.platform'),
    },
    {
      content: t('testimonials.items.1.content'),
      author: t('testimonials.items.1.author'),
      platform: t('testimonials.items.1.platform'),
    },
    {
      content: t('testimonials.items.2.content'),
      author: t('testimonials.items.2.author'),
      platform: t('testimonials.items.2.platform'),
    },
    {
      content: t('testimonials.items.3.content'),
      author: t('testimonials.items.3.author'),
      platform: t('testimonials.items.3.platform'),
    },
    {
      content: t('testimonials.items.4.content'),
      author: t('testimonials.items.4.author'),
      platform: t('testimonials.items.4.platform'),
    },
    {
      content: t('testimonials.items.5.content'),
      author: t('testimonials.items.5.author'),
      platform: t('testimonials.items.5.platform'),
    },
    {
      content: t('testimonials.items.6.content'),
      author: t('testimonials.items.6.author'),
      platform: t('testimonials.items.6.platform'),
    },
    {
      content: t('testimonials.items.7.content'),
      author: t('testimonials.items.7.author'),
      platform: t('testimonials.items.7.platform'),
    },
    {
      content: t('testimonials.items.8.content'),
      author: t('testimonials.items.8.author'),
      platform: t('testimonials.items.8.platform'),
    },
    {
      content: t('testimonials.items.9.content'),
      author: t('testimonials.items.9.author'),
      platform: t('testimonials.items.9.platform'),
    },
    {
      content: t('testimonials.items.10.content'),
      author: t('testimonials.items.10.author'),
      platform: t('testimonials.items.10.platform'),
    },
    {
      content: t('testimonials.items.11.content'),
      author: t('testimonials.items.11.author'),
      platform: t('testimonials.items.11.platform'),
    },
  ])

  return (
    <section id="testimonials" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-12">
        <SectionHeader
          eyebrow={t('testimonials.eyebrow')}
          title={t('testimonials.title')}
          copy={t('testimonials.copy')}
          dotTone="sage"
          copyClass="max-w-[56ch]"
        />

        <Carousel.Root
          loop
          autoplay
          autoplayInterval={5200}
          pauseOnHover
          pauseOnFocus
          align="start"
          class="space-y-6"
        >
          <Carousel.Viewport class="overflow-x-auto scroll-smooth snap-x snap-mandatory [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            <Carousel.Track class="flex gap-5">
              <For each={items()}>
                {(item, idx) => (
                  <Carousel.Item
                    class={[
                      (['inview-1', 'inview-2', 'inview-3'] as const)[Math.min(idx(), 2)] ??
                        'inview-3',
                      'w-full shrink-0 snap-start md:w-[calc(50%-0.625rem)] lg:w-[calc(33.333%-0.834rem)]',
                    ]}
                  >
                    <figure class="specimen-card m-0 flex h-full min-h-[220px] flex-col justify-between gap-6 p-6 sm:p-7">
                      <blockquote class="m-0 font-mono text-[13.5px] font-light leading-[1.78] text-[var(--ink)]">
                        “{item.content}”
                      </blockquote>
                      <figcaption class="flex items-center justify-between gap-3 border-t border-[var(--border)] pt-3.5 font-mono text-[11.5px]">
                        <span class="font-semibold text-[var(--ink)]">{item.author}</span>
                        <span class="text-[var(--subtle)]">{item.platform}</span>
                      </figcaption>
                    </figure>
                  </Carousel.Item>
                )}
              </For>
            </Carousel.Track>
          </Carousel.Viewport>

          <div class="inview-2 flex items-center justify-between gap-4">
            <Carousel.IndicatorGroup class="flex items-center gap-1.5">
              <For each={items()}>
                {(_, idx) => (
                  <Carousel.Indicator
                    index={idx()}
                    aria-label={`Slide ${idx() + 1}`}
                    class="relative h-2 w-2 cursor-pointer rounded-full border border-[var(--border-strong)] bg-[var(--border-strong)]/25 [transition-property:width,background-color,border-color,transform] duration-320 ease-[cubic-bezier(0.22,1,0.36,1)] hover:(scale-110 border-[var(--accent)]/70) data-[active]:(w-7 scale-100 border-[var(--accent)] bg-[var(--accent)])"
                  />
                )}
              </For>
            </Carousel.IndicatorGroup>

            <div class="flex items-center gap-2">
              <Carousel.Previous
                aria-label="Previous testimonial"
                class="inline-flex size-9 cursor-pointer items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] [transition-property:border-color,color,transform,opacity] duration-180 ease-out hover:(border-[var(--accent)] text-[var(--accent)]) active:scale-95 disabled:(cursor-not-allowed opacity-40)"
              >
                <span class="i-lucide-chevron-left block size-4" />
              </Carousel.Previous>
              <Carousel.Next
                aria-label="Next testimonial"
                class="inline-flex size-9 cursor-pointer items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] [transition-property:border-color,color,transform,opacity] duration-180 ease-out hover:(border-[var(--accent)] text-[var(--accent)]) active:scale-95 disabled:(cursor-not-allowed opacity-40)"
              >
                <span class="i-lucide-chevron-right block size-4" />
              </Carousel.Next>
            </div>
          </div>
        </Carousel.Root>
      </div>
    </section>
  )
}
