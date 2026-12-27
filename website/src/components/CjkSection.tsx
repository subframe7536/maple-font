import type { JSX } from '@solidjs/web'
import { For } from 'solid-js'

import { CJK_ALIGNMENT_ROWS } from '../data/samples'
import { useI18n } from '../i18n'
import { SectionHeader } from './ui'

const ROW_FONT_FAMILY: Record<string, string> = {
  CN: '"Maple Mono VF", "Maple Mono CJK CN", monospace',
  TC: '"Maple Mono VF", "Maple Mono CJK TC", monospace',
  JP: '"Maple Mono VF", "Maple Mono CJK JP", monospace',
  KR: '"Maple Mono VF", "Maple Mono CJK KR", monospace',
}

export function CjkSection(): JSX.Element {
  const { t } = useI18n()

  return (
    <section id="cjk" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-12">
        <SectionHeader
          eyebrow={t('cjk.eyebrow')}
          title={t('cjk.title')}
          copy={t('cjk.copy')}
          dotTone="sage"
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Pure native text flow with CSS ::after 2ch dashed ruler — identical content on all viewports */}
        <div class="inview-1">
          <div class="specimen-card overflow-x-auto p-4 sm:p-7 lg:p-8">
            <div class="space-y-1.5 font-mono sm:space-y-2">
              <For each={CJK_ALIGNMENT_ROWS}>
                {(row) => (
                  <div class="flex items-center gap-2.5 sm:gap-4">
                    <span class="w-7 shrink-0 text-[10.5px] font-medium tracking-[0.06em] text-[var(--subtle)] sm:w-9 sm:text-[12px]">
                      {row.code}
                    </span>
                    <span
                      class="cjk-ruler text-[15px] leading-[1.2] text-[var(--ink)] md:text-[19px] lg:text-[26px] xl:text-[30px]"
                      style={{
                        ...(ROW_FONT_FAMILY[row.code]
                          ? { 'font-family': ROW_FONT_FAMILY[row.code] }
                          : {}),
                        ...(row.code === 'SYM' ? { 'font-feature-settings': '"calt" 0' } : {}),
                      }}
                    >
                      {row.cells.join('')}
                    </span>
                  </div>
                )}
              </For>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
