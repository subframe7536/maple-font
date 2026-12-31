import type { JSX } from '@solidjs/web'
import { createMemo } from 'solid-js'

import {
  CJK_REGION_BY_KEY,
  cjkFontFamily,
  type CjkLocale,
  type FontWidth,
  widthFontFamily,
} from '../../data/features'
import type { PlaygroundTextPresetId } from '../../data/playground'
import { useI18n } from '../../i18n'
import type { NerdFontVariant } from '../../lib/release-matrix'
import {
  LigatureTextarea,
  PillTab,
  PillTabsList,
  SampleCard,
  SampleCardControls,
  SampleCardHeader,
  TabsRoot,
} from '../ui'
import { TypographyControlsContent } from './TypographyControls'

export interface PlaygroundEditorCardProps {
  weight: number
  setWeight: (value: number) => void
  fontSize: number
  setFontSize: (value: number) => void
  lineHeight: number
  setLineHeight: (value: number) => void
  width: FontWidth
  setWidth: (value: FontWidth) => void
  cjk: CjkLocale
  nerdFont: NerdFontVariant
  italic: boolean
  setItalic: (value: boolean) => void
  code: string
  setCode: (value: string) => void
  textPreset: PlaygroundTextPresetId
  onSelectPreset: (preset: PlaygroundTextPresetId) => void
  onShare: () => void
  onReset: () => void
  canReset: boolean
  shareCopied: boolean
  placeholder?: string
  featureSettings: string
}

export function PlaygroundEditorCard(props: PlaygroundEditorCardProps): JSX.Element {
  const { t } = useI18n()
  const editorFontFamily = createMemo(() => {
    const nf = props.nerdFont !== 'none' ? '"Maple Preview NF", ' : ''
    const cjk =
      props.cjk !== 'none' ? `${cjkFontFamily(CJK_REGION_BY_KEY[props.cjk], props.width)}, ` : ''
    return `${nf}${cjk}${widthFontFamily(props.width)}`
  })

  return (
    <SampleCard class="flex min-h-0 flex-1 flex-col">
      <SampleCardHeader class="shrink-0 flex-nowrap gap-2 px-3 py-2 sm:px-5 sm:py-2.5">
        <div class="no-scrollbar min-w-0 flex-1 overflow-x-auto">
          <TabsRoot
            value={props.textPreset}
            onValueChange={(value) => props.onSelectPreset(value as PlaygroundTextPresetId)}
          >
            <PillTabsList>
              <PillTab value="markdown">{t('playground.presetMarkdown')}</PillTab>
              <PillTab value="math">{t('playground.presetMath')}</PillTab>
              <PillTab value="code">{t('playground.presetCode')}</PillTab>
              <PillTab value="features">{t('playground.presetFeatures')}</PillTab>
              <PillTab value="custom">{t('playground.presetCustom')}</PillTab>
            </PillTabsList>
          </TabsRoot>
        </div>

        <div class="flex shrink-0 items-center gap-1 sm:gap-1.5">
          <button
            type="button"
            onClick={props.onShare}
            title={props.shareCopied ? t('playground.sharedBtn') : t('playground.shareBtn')}
            aria-label={props.shareCopied ? t('playground.sharedBtn') : t('playground.shareBtn')}
            class={[
              'inline-flex h-8 cursor-pointer items-center justify-center gap-1.5 rounded-full border px-2 font-mono text-xs transition-colors sm:px-2.5',
              props.shareCopied
                ? 'border-accent-alt/50 bg-accent-alt-soft text-accent-alt'
                : 'border-border bg-surface/75 text-muted hover:(border-border-strong bg-surface text-ink)',
            ]}
          >
            <span class={props.shareCopied ? 'i-lucide-check text-sm' : 'i-lucide-link-2 text-sm'} />
            <span class="hidden sm:inline">
              {props.shareCopied ? t('playground.sharedBtn') : t('playground.shareBtn')}
            </span>
          </button>

          <button
            type="button"
            disabled={!props.canReset}
            onClick={props.onReset}
            title={t('playground.reset')}
            aria-label={t('playground.reset')}
            class={[
              'inline-flex h-8 items-center justify-center gap-1.5 rounded-full border border-border bg-surface/75 px-2 font-mono text-xs transition-colors sm:px-2.5',
              props.canReset
                ? 'cursor-pointer text-muted hover:(border-border-strong bg-surface text-ink)'
                : 'cursor-not-allowed text-subtle opacity-45',
            ]}
          >
            <span class="i-lucide-rotate-ccw text-sm" />
            <span class="hidden sm:inline">{t('playground.reset')}</span>
          </button>
        </div>
      </SampleCardHeader>

      {/* Desktop inline typography controls */}
      <div class="hidden shrink-0 lg:block">
        <SampleCardControls class="px-5 py-3">
          <TypographyControlsContent
            weight={props.weight}
            setWeight={props.setWeight}
            fontSize={props.fontSize}
            setFontSize={props.setFontSize}
            lineHeight={props.lineHeight}
            setLineHeight={props.setLineHeight}
            width={props.width}
            setWidth={props.setWidth}
            cjk={props.cjk}
            italic={props.italic}
            setItalic={props.setItalic}
          />
        </SampleCardControls>
      </div>

      <LigatureTextarea
        mode="scroll"
        value={props.code}
        onInput={props.setCode}
        placeholder={props.placeholder}
        ariaLabel="Playground code preview"
        containerClass="min-h-0 w-full flex-1"
        class="p-4 sm:p-6"
        style={{
          '--ff': editorFontFamily(),
          'font-size': `${props.fontSize}px`,
          'line-height': String(props.lineHeight),
          'font-weight': String(props.weight),
          'font-variation-settings': `"wght" ${props.weight}`,
          'font-style': props.italic ? 'italic' : 'normal',
          'font-feature-settings': props.featureSettings,
        }}
      />
    </SampleCard>
  )
}
