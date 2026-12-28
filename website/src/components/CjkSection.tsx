import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import {
  CJK_ALIGNMENT_ROWS,
  type CjkRegion,
  type CjkSceneId,
} from '../data/samples'
import { useI18n } from '../i18n'
import { PillTab, PillTabsList, SectionHeader, SegmentedControl, TabsRoot } from './ui'

interface UnifiedLine {
  region: CjkRegion
  text: string
}

const ROW_FONT_FAMILY: Record<string, string> = {
  CN: '"Maple Mono VF", "Maple Mono CJK CN", monospace',
  TC: '"Maple Mono VF", "Maple Mono CJK TC", monospace',
  JP: '"Maple Mono VF", "Maple Mono CJK JP", monospace',
  KR: '"Maple Mono VF", "Maple Mono CJK KR", monospace',
}

const REGION_MAPLE_FONT: Record<CjkRegion, string> = {
  cn: '"Maple Mono VF", "Maple Mono CJK CN", "Maple Mono CJK Subset", monospace',
  tc: '"Maple Mono VF", "Maple Mono CJK TC", "Maple Mono CJK Subset", monospace',
  jp: '"Maple Mono VF", "Maple Mono CJK JP", "Maple Mono CJK Subset", monospace',
  kr: '"Maple Mono VF", "Maple Mono CJK KR", "Maple Mono CJK Subset", monospace',
}

const SYSTEM_FALLBACK_FONT: Record<CjkRegion, string> = {
  cn: 'ui-monospace, Menlo, Consolas, "PingFang SC", "Microsoft YaHei", sans-serif',
  tc: 'ui-monospace, Menlo, Consolas, "PingFang TC", "Microsoft JhengHei", sans-serif',
  jp: 'ui-monospace, Menlo, Consolas, "Hiragino Sans", "Yu Gothic", sans-serif',
  kr: 'ui-monospace, Menlo, Consolas, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif',
}

const UNIFIED_SCENES: Record<CjkSceneId, readonly UnifiedLine[]> = {
  table: [
    { region: 'cn', text: '| Task    | Locale | Summary                | Status  | Time  |' },
    { region: 'cn', text: '| ------- | ------ | ---------------------- | ------- | ----- |' },
    { region: 'cn', text: '| Build   | zh-CN  | 构建简体中文字体子集   | Success | 1.24s |' },
    { region: 'tc', text: '| Check   | zh-TW  | 型別檢查與繁體字型對齊 | Passed  | 0.82s |' },
    { region: 'jp', text: '| Preview | ja-JP  | 日本語サブセットを更新 | Success | 0.56s |' },
    { region: 'kr', text: '| Verify  | ko-KR  | 한글 문자 정렬 확인    | Passed  | 0.31s |' },
  ],
  terminal: [
    { region: 'cn', text: 'LOCALE  TASK     SUMMARY                 STATUS    TIME' },
    { region: 'cn', text: 'zh-CN   build    构建简体中文字体子集    SUCCESS   1.24s' },
    { region: 'tc', text: 'zh-TW   check    型別檢查與繁體字型對齊  PASSED    0.82s' },
    { region: 'jp', text: 'ja-JP   preview  日本語サブセットを更新  SUCCESS   0.56s' },
    { region: 'kr', text: 'ko-KR   verify   한글 문자 정렬 확인     PASSED    0.31s' },
  ],
  code: [
    { region: 'cn', text: '// 获取当前用户的字体与主题配置，若为空则回退至默认宽距选项' },
    { region: 'tc', text: '// 取得目前使用者的字型與主題設定，若為空則回退至預設寬距選項' },
    { region: 'jp', text: '// 現在のユーザー設定を読み込み、未設定の場合は既定値を使用' },
    { region: 'kr', text: '// 현재 사용자 글꼴 및 테마 설정을 불러오고, 없으면 기본값 사용' },
    { region: 'cn', text: 'const config = await loadUserConfig({ width: 600, cjk: true })' },
  ],
  punctuation: [
    { region: 'cn', text: '「Maple Mono」是一款等宽字体。（Hello World）[你好，世界] ￥100' },
    { region: 'tc', text: '「Maple Mono」是一款等寬字型。（Hello World）[你好，世界] NT$100' },
    { region: 'jp', text: '「Maple Mono」は等幅フォント。（Hello World）[こんにちは] ¥100' },
    { region: 'kr', text: '「Maple Mono」는 고정폭 글꼴입니다。（Hello World）[안녕] ₩100' },
  ],
}

export function CjkSection(): JSX.Element {
  const { t } = useI18n()
  const [scene, setScene] = createSignal<CjkSceneId>('table')
  const [useFallback, setUseFallback] = createSignal(false)

  return (
    <section id="cjk" class="editorial-rule py-24 sm:py-28">
      <div class="section-shell space-y-12">
        <SectionHeader
          eyebrow={t('cjk.eyebrow')}
          title={t('cjk.title')}
          copy={t('cjk.copy')}
          dotTone="sage"
          class="max-w-[58ch]"
          copyClass="max-w-[56ch]"
        />

        {/* Classic 24-cell multi-language 2:1 alignment overview */}
        <div class="inview-1 specimen-card overflow-x-auto p-4 sm:p-7 lg:p-8">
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
                      'font-family': ROW_FONT_FAMILY[row.code] ?? REGION_MAPLE_FONT.cn,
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

        {/* Real mixed-layout comparison scenes (all 4 CJK regions combined in one box) */}
        <div class="inview-2 specimen-card overflow-hidden">
          <div class="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-4 py-3 sm:px-6">
            <div class="max-w-full overflow-x-auto pb-0.5">
              <TabsRoot
                value={scene()}
                onValueChange={(v) => setScene(v as CjkSceneId)}
              >
                <PillTabsList>
                  <PillTab value="table">{t('cjk.sceneTable')}</PillTab>
                  <PillTab value="terminal">{t('cjk.sceneTerminal')}</PillTab>
                  <PillTab value="code">{t('cjk.sceneCode')}</PillTab>
                  <PillTab value="punctuation">{t('cjk.scenePunct')}</PillTab>
                </PillTabsList>
              </TabsRoot>
            </div>

            <SegmentedControl<'maple' | 'fallback'>
              ariaLabel="Compare CJK font"
              value={useFallback() ? 'fallback' : 'maple'}
              onValueChange={(v) => setUseFallback(v === 'fallback')}
              options={[
                { value: 'maple', label: 'Maple Mono CJK' },
                { value: 'fallback', label: t('cjk.systemFallback') },
              ]}
            />
          </div>

          <div class="overflow-x-auto p-5 sm:p-8">
            <div class="space-y-1">
              <For each={UNIFIED_SCENES[scene()]}>
                {(line) => {
                  const fontFamily = () =>
                    useFallback() ? SYSTEM_FALLBACK_FONT[line.region] : REGION_MAPLE_FONT[line.region]
                  return (
                    <div class="min-w-max">
                      <span
                        class="cjk-ruler inline-block whitespace-pre text-[15px] leading-[1.85] text-[var(--ink)] sm:text-[18px]"
                        style={{
                          'font-family': fontFamily(),
                          'font-feature-settings': useFallback() ? 'normal' : '"calt" 1',
                        }}
                      >
                        {line.text}
                      </span>
                    </div>
                  )
                }}
              </For>
            </div>
          </div>
        </div>

      </div>
    </section>
  )
}
