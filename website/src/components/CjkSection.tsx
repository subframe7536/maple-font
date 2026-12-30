import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import {
  CJK_ALIGNMENT_ROWS,
  type CjkRegion,
  type CjkSceneId,
} from '../data/samples'
import { useI18n } from '../i18n'
import { PillTab, PillTabsList, SampleCard, SampleCardHeader, SampleCardStage, SectionHeader, Switch, TabsRoot } from './ui'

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
  cn: '"Maple Mono VF", "PingFang SC", "Microsoft YaHei", ui-monospace, monospace',
  tc: '"Maple Mono VF", "PingFang TC", "Microsoft JhengHei", ui-monospace, monospace',
  jp: '"Maple Mono VF", "Hiragino Sans", "Yu Gothic", ui-monospace, monospace',
  kr: '"Maple Mono VF", "Apple SD Gothic Neo", "Malgun Gothic", ui-monospace, monospace',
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
    { region: 'cn', text: 'LOCALE  TASK     SUMMARY                 STATUS    TIME ' },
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
    <section id="cjk" class="editorial-section">
      <div class="section-shell space-y-8">
        <SectionHeader
          eyebrow={t('cjk.eyebrow')}
          title={t('cjk.title')}
        />

        {/* Classic 24-cell multi-language 2:1 alignment overview */}
        <div class="inview-1 specimen-card card-px overflow-x-auto py-5 sm:py-7">
          <div class="space-y-1.5 font-mono sm:space-y-2">
            <For each={CJK_ALIGNMENT_ROWS}>
              {(row) => (
                <div class="flex items-center gap-2.5 sm:gap-4">
                  <span class="w-7 shrink-0 text-xs font-medium tracking-wider text-subtle sm:w-9">
                    {row.code}
                  </span>
                  <span
                    class="cjk-ruler text-ink"
                    style={{
                      '--ff': ROW_FONT_FAMILY[row.code] ?? REGION_MAPLE_FONT.cn,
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
        <SampleCard class="inview-2">
          <SampleCardHeader>
            {/* Optical alignment: align first tab text with the card text rail */}
            <div class="no-scrollbar -ml-[6px] min-w-0 max-w-full overflow-x-auto sm:-ml-[15px]">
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

            <label class="flex shrink-0 cursor-pointer items-center gap-2 font-mono text-xs font-medium text-muted select-none">
              <Switch
                checked={useFallback()}
                onCheckedChange={setUseFallback}
                ariaLabel={t('cjk.systemFallback')}
              />
              <span>{t('cjk.systemFallback')}</span>
            </label>
          </SampleCardHeader>

          <SampleCardStage class="overflow-x-auto">
            <div class="space-y-1">
              <For each={UNIFIED_SCENES[scene()]}>
                {(line) => {
                  const fontFamily = () =>
                    useFallback() ? SYSTEM_FALLBACK_FONT[line.region] : REGION_MAPLE_FONT[line.region]
                  return (
                    <div class="min-w-max">
                      <span
                        class="cjk-ruler inline-block whitespace-pre text-base leading-loose text-ink sm:text-xl"
                        style={{
                          '--ff': fontFamily(),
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
          </SampleCardStage>
        </SampleCard>

      </div>
    </section>
  )
}
