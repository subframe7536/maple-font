import type { JSX } from '@solidjs/web'
import { For, createSignal } from 'solid-js'

import { useI18n } from '../i18n'
import { PillTab, PillTabsList, SectionHeader, Switch, TabsPanel, TabsRoot } from './ui'

type CategoryId = 'latin' | 'math' | 'supsub' | 'greek' | 'arrows' | 'braille' | 'flowers' | 'box'

interface GlyphGroup {
  id: CategoryId
  label: string
  chars: readonly string[]
}

const ASCII_PRINTABLE = Array.from({ length: 94 }, (_, idx) => String.fromCharCode(0x21 + idx))

// Every single codepoint below is verified present in woff2/variable/MapleMono[wght]-VF.woff2 (1923 cmap / 2517 glyphs).
const GLYPH_GROUPS: readonly GlyphGroup[] = [
  {
    id: 'latin',
    label: 'Latin',
    chars: ASCII_PRINTABLE,
  },
  {
    id: 'math',
    label: 'Math',
    chars: Array.from(
      '±×÷∀∁∂∃∄∅∆∇∈∉∊∋∌∍∎∏∐∑−∓∔∕∖∗∘∙√∛∜∝∞∟∠∡∢∣∤∥∦∧∨∩∪∫∬∭∮∯∰∱∲∳∴∵∶∷∸∹∺∻∼∽∾∿≀≁≂≃≄≅≆≇≈≉≊≋≌≍≎≏≐≑≒≓≔≕≖≗≘≙≚',
    ),
  },
  {
    id: 'supsub',
    label: 'Sup/Sub',
    chars: Array.from('²³¹¼½¾⁰ⁱ⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₔₕₖₗₘₙₚₛₜ↊↋Ⓘⓧ'),
  },
  {
    id: 'greek',
    label: 'Greek',
    chars: Array.from(
      'Ά·ΈΉΊΌΎΏΐΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩΪΫάέήίΰαβγδεζηθικλμνξοπρςστυφχψωϊϋόύώϏϕϖϗϲϳϴϵ϶ϷϸϹϺϻϽϾϿ',
    ),
  },
  {
    id: 'arrows',
    label: 'Arrows',
    chars: Array.from(
      '←↑→↓↔↕↖↗↘↙↝↞↠↢↣↤↥↦↧↩↪↭↯↰↱↲↳↵↺↻↼↽↾↿⇀⇁⇂⇃⇄⇆⇉⇋⇌⇐⇑⇒⇓⇔⇕⇖⇗⇘⇙⇚⇛⇞⇟⇠⇡⇢⇣⇤⇥⇦⇧⇨⇩⇪⇸⇻⟵⟶⟷⟸⟹⟺⟻⟼⤀⤎⤏⤔⤕⤖⤜⥊⬚⭘',
    ),
  },
  {
    id: 'braille',
    label: 'Braille',
    chars: Array.from(
      '⠁⠄⠆⠉⠌⠏⠑⠔⠗⠚⠜⠟⠢⠥⠧⠪⠭⠯⠲⠵⠸⠺⠽⡀⡃⡅⡈⡋⡍⡐⡓⡖⡘⡛⡞⡡⡣⡦⡩⡬⡮⡱⡴⡶⡹⡼⡿⢁⢄⢇⢊⢌⢏⢒⢔⢗⢚⢝⢟⢢⢥⢨⢪⢭⢰⢳⢵⢸⢻⢽⣀⣃⣆⣈⣋⣎⣑⣓⣖⣙⣛⣞⣡⣤⣦⣩⣬⣯⣱⣴⣷⣺⣼⣿',
    ),
  },
  {
    id: 'flowers',
    label: 'Flowers',
    chars: Array.from(
      '✡✢✣✤✥✦✱✲✳✴✵✶✷✸✹✺✻✼✽✾✿❀❁❂❃❄❅❆❇❈❉❊❋❖❘❙❚❤❮❯❰❱➔➜➝➞➤➧★☆☐☑☒☛☦☨☩♔♕♖♗♘♙♚♛♜♝♞♟♠♡♢♣♤♥♦♧♪♭♮♯♰♱⚐⚑⚔⚠⚡⛝⛶■□▩▪',
    ),
  },
  {
    id: 'box',
    label: 'Box',
    chars: Array.from(
      '▀▁▂▃▄▅▆▇█▉▊▋▌▍▎▏▐░▒▓▔▕▖▗▘▙▚▛▜▝▞▟─━│┃┄┅┆┇┈┉┊┋┌┍┎┏┐┑┒┓└┕⌂⌃⌄⌈⌉⌊⌋⌑⌘⌢⌣⌥⌦⌫⌬⎾⎿⏋⏌⏎⏏⏣⏵⏸⏺⏻₣₦₩₫€₹₺₽₿',
    ),
  },
]

const GROUP_LOOKUP = new Map(GLYPH_GROUPS.map((g) => [g.id, g]))

function formatCodepoint(ch: string): string {
  const cp = ch.codePointAt(0) ?? 0
  return `U+${cp.toString(16).toUpperCase().padStart(4, '0')}`
}

export function GlyphsSection(): JSX.Element {
  const { t } = useI18n()
  const [selected, setSelected] = createSignal<{ glyph: string; category: string }>({
    glyph: '@',
    category: 'Latin',
  })
  const [italicOn, setItalicOn] = createSignal(false)
  const [wireframeOn, setWireframeOn] = createSignal(false)

  const featureSettings = '"zero" 0'

  return (
    <section id="glyphs" class="editorial-rule py-24 sm:py-32">
      <div class="section-shell space-y-12">
        <div class="flex flex-wrap items-end justify-between gap-6">
          <SectionHeader
            eyebrow={t('glyphs.eyebrow')}
            title={t('glyphs.title')}
            copy={t('glyphs.copy')}
            dotTone="sage"
            class="max-w-[58ch]"
            copyClass="max-w-[56ch]"
          />

          <div class="inview-1 inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--surface)]/80 px-4 py-1.5 font-mono text-[11.5px] tabular-nums text-[var(--muted)]">
            <span class="size-1.5 rounded-full bg-[var(--accent)]" />
            <span>1,923 codepoints · 2,517 glyphs</span>
          </div>
        </div>

        {/* Left: giant specimen inspector | Right: rich interactive glyph grid */}
        <div class="grid grid-cols-1 items-stretch gap-6 lg:grid-cols-[minmax(0,0.78fr)_minmax(0,1.22fr)]">
          {/* Giant live glyph inspector */}
          <div class="inview-1 specimen-card flex flex-col justify-between gap-6 p-6 sm:p-8">
            <div class="flex items-center justify-between gap-3 font-mono text-[11.5px]">
              <span class="rounded-full bg-[var(--accent-soft)] px-2.5 py-0.5 font-medium text-[var(--accent)]">
                {selected().category}
              </span>
              <span class="tabular-nums text-[var(--subtle)]">
                {formatCodepoint(selected().glyph)}
              </span>
            </div>

            {/* Monumental glyph with exact Maple Mono VF metric guides */}
            <div class="relative flex min-h-[260px] items-center justify-center sm:min-h-[320px]">
              <div class="relative inline-flex items-center justify-center px-10">
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute inset-x-0 top-0 border-t border-dashed border-[var(--accent-line)]/55"
                />
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute inset-x-0 top-[21.21%] border-t border-dashed border-[var(--border-strong)]"
                />
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute inset-x-0 top-[35.61%] border-t border-dashed border-[var(--border-strong)]/80"
                />
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute inset-x-0 top-[77.27%] border-t border-dashed border-[var(--accent-line)]/75"
                />
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute inset-x-0 bottom-0 border-t border-dashed border-[var(--accent-line)]/55"
                />
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute inset-y-0 left-1/2 -translate-x-1/2 border-l border-dashed border-[var(--border)]"
                />

                <span
                  class={`relative z-10 select-none font-mono text-[clamp(7rem,14vw,11.5rem)] font-medium leading-[1.32] transition-colors duration-150 ${
                    italicOn() ? 'italic' : 'not-italic'
                  } ${wireframeOn() ? 'text-transparent' : 'text-[var(--ink)]'}`}
                  style={{
                    'font-feature-settings': featureSettings,
                    ...(wireframeOn()
                      ? {
                          '-webkit-text-fill-color': 'transparent',
                          '-webkit-text-stroke': '2px var(--accent)',
                          'paint-order': 'stroke fill',
                        }
                      : {}),
                  }}
                >
                  {selected().glyph}
                </span>
              </div>
            </div>

            {/* Quick live toggles for inspecting wireframe outline & italic */}
            <div class="flex flex-wrap items-center justify-between gap-4 pt-2 font-mono text-[12px]">
              <label class="inline-flex cursor-pointer items-center gap-2.5 text-[var(--muted)]">
                <Switch
                  ariaLabel="Toggle Wireframe"
                  checked={wireframeOn()}
                  onCheckedChange={setWireframeOn}
                  tone="sage"
                />
                <span>Wireframe</span>
              </label>

              <label class="inline-flex cursor-pointer items-center gap-2.5 text-[var(--muted)]">
                <Switch
                  ariaLabel="Toggle Italic"
                  checked={italicOn()}
                  onCheckedChange={setItalicOn}
                />
                <span class="italic">Italic</span>
              </label>
            </div>
          </div>

          {/* Right: tabbed dense glyph specimen grid (Latin default) */}
          <TabsRoot defaultValue="latin" class="inview-2 specimen-card flex flex-col overflow-hidden">
            <div class="border-b border-[var(--border)] bg-[var(--surface-elevated)]/80 px-4 py-3 overflow-x-auto">
              <PillTabsList>
                <For each={GLYPH_GROUPS}>
                  {(group) => <PillTab value={group.id}>{group.label}</PillTab>}
                </For>
              </PillTabsList>
            </div>

            <For each={GLYPH_GROUPS}>
              {(group) => {
                const label = () => GROUP_LOOKUP.get(group.id)?.label ?? group.label
                return (
                  <TabsPanel
                    value={group.id}
                    class="h-[480px] overflow-y-auto p-4 sm:h-[580px] sm:p-5 lg:h-[632px] [[hidden]]:hidden"
                  >
                    <div class="grid grid-cols-7 gap-1.5 sm:grid-cols-9 md:grid-cols-10">
                      <For each={group.chars}>
                        {(glyph) => {
                          const isActive = () => selected().glyph === glyph
                          return (
                            <button
                              type="button"
                              onPointerEnter={() => setSelected({ glyph, category: label() })}
                              onFocus={() => setSelected({ glyph, category: label() })}
                              onClick={() => setSelected({ glyph, category: label() })}
                              aria-label={`${glyph} ${formatCodepoint(glyph)}`}
                              class={`flex aspect-square cursor-pointer items-center justify-center rounded-[8px] border font-mono text-[20px] leading-none outline-none transition-colors sm:text-[22px] ${
                                italicOn() ? 'italic' : 'not-italic'
                              } ${
                                isActive()
                                  ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                                  : 'border-transparent bg-[var(--bg)]/55 text-[var(--ink)] hover:(border-[var(--border-strong)] bg-[var(--surface-elevated)])'
                              }`}
                              style={{ 'font-feature-settings': featureSettings }}
                            >
                              {glyph}
                            </button>
                          )
                        }}
                      </For>
                    </div>
                  </TabsPanel>
                )
              }}
            </For>
          </TabsRoot>
        </div>
      </div>
    </section>
  )
}
