export interface CodeSample {
  id: string
  label: string
  filename: string
  code: string
}

export const HERO_SPECIMEN_CODE = `// [TODO] Keep your agent loop calm and readable
export const runAgent = async (prompt: string) => {
  const score = (v: number) => (v >= 0.85 ? "ready" : "retry");
  const result = await invoke({ prompt, temperature: 0.2 });

  if (result !== null && result.status === 200) {
    return { tag: score(result.confidence), flow: "smooth" };
  }
  return { tag: "fallback", note: "0xA12 -> retry" };
};`

export const NORMAL_PRESET_CODE = `class Test {
  private name: string;

  @Log
  public query(): void {
    console.log(\`Hello, \${this.name} -->\`);
  }
}`

export const QUICK_OPENTYPE_CODE = `// Toggle OpenType features on the left
const maple = { name: "Maple Mono", zero: 0, port: 8070 };
const check = (a: number, b: number) => a === b && a !== 0;
const stream = input >>= parse ->> format;

// Normalizable symbols: @Log $HOME & % Q -> =>
const glyph = "agilr7Zzfuy?.,; | []";`

export const FEATURE_PREVIEW_TABS: readonly CodeSample[] = [
  {
    id: 'markdown',
    label: 'Markdown',
    filename: 'NOTES.md',
    code: `# Maple Mono — Agent Notes

> Calm, rounded monospace for **prompts**, **plans**, and **code** -> \`v8.0\`

## Checklist
- [x] Smart ligatures: \`===\`, \`!==\`, \`=>\`, \`>>=\`, \`-|>\`
- [x] Normalizable symbols: \`@agent\`, \`$HOME\`, \`&\`, \`%\`, \`Q\`, \`0\` (port \`8070\`)
- [ ] [TODO] Enable browser font builder ([#906](https://github.com/subframe7536/maple-font/issues/906))

| Variant | Width | Best For                        | Status |
| ------- | ----- | ------------------------------- | ------ |
| Default | 600u  | Expressive coding & reading     | Ready  |
| Narrow  | 550u  | Dense diffs & split terminals   | Ready  |
| Slim    | 500u  | Wide tables & compact logs      | Ready  |`,
  },
  {
    id: 'tsx',
    label: 'TSX',
    filename: 'agent.tsx',
    code: `// Toggle OpenType features on the left
const maple = { name: "Maple Mono", zero: 0, port: 8070 };
const check = (a: number, b: number) => a === b && a !== 0;
export const Badge = () => (
  <span data-ok={check(1, 1)}>@agent $HOME & % Q -> =></span>
);`,
  },
  {
    id: 'vue',
    label: 'Vue',
    filename: 'Agent.vue',
    code: `<script setup lang="ts">
const flow = async (prompt: string) =>
  prompt !== "" ? "ready => 0xA12" : "retry";
// Normalizable glyphs: agilr7Zzfuy?.,; | []
</script>`,
  },
  {
    id: 'python',
    label: 'Python',
    filename: 'agent.py',
    code: `# Normalize @ $ % & Q and ligatures
@trace(level="info")
def evaluate(score: float, limit: float = 0.85) -> str:
    if score >= limit and score != 0:
        return "ready -> ship"
    return "retry <= 70%"  # cv09 & cv64`,
  },
  {
    id: 'java',
    label: 'Java',
    filename: 'Agent.java',
    code: `@SuppressWarnings("all")
public final class Agent {
  private final int port = 8070;
  public boolean ready(String p) {
    return p != null && p.length() >= 1 && port == 8070;
  }
}`,
  },
  {
    id: 'go',
    label: 'Go',
    filename: 'agent.go',
    code: `package main

func Ready(score float64, port int) bool {
    ok := score >= 0.85 && port != 0
    return ok // [TODO] check 0xA12 -> retry
}`,
  },
  {
    id: 'rust',
    label: 'Rust',
    filename: 'pipeline.rs',
    code: `// Test zero, cv02, cv08, ss01, ss08
fn run(port: u16) -> bool {
    let valid = port >= 1000 && port != 8070;
    let flag = match valid {
        true => 0xA12 == 0xA12,
        false => false,
    };
    println!("@agent {} => {}", port, flag);
    flag
}`,
  },
  {
    id: 'cpp',
    label: 'C++',
    filename: 'agent.cpp',
    code: `template <typename T>
auto ready(const T& v, int limit = 0) -> bool {
    return v >= limit && v != 8070; // 1>>4 Vec<R<T>>
}`,
  },
  {
    id: 'csharp',
    label: 'C#',
    filename: 'Agent.cs',
    code: `public record Agent(string Name, int Port = 8070) {
  public bool IsReady(int score) =>
    Name is not null && score >= 85 && Port != 0;
}`,
  },
]

export interface LigatureGroup {
  id: string
  label: string
  items: readonly string[]
}

export const REGULAR_LIGATURE_GROUPS: readonly LigatureGroup[] = [
  {
    id: 'compare',
    label: 'Comparisons',
    items: ['==', '===', '!=', '!==', '<=', '>=', '=/=', '=!=', '~='],
  },
  {
    id: 'arrows',
    label: 'Arrows & Pipes',
    items: ['->', '=>', '<-', '|>', '<|', '<|>', '>>=', '->>', '<=>'],
  },
  {
    id: 'operators',
    label: 'Operators',
    items: ['&&', '||', '??', '::', ':::', '++', '+++', '...', '..<', '?:', ':='],
  },
  {
    id: 'comments',
    label: 'Comments & Escapes',
    items: ['//', '///', '/*', '*/', '<!--', '-->', '#!', '#?', '\\\\'],
  },
  {
    id: 'tags',
    label: 'Status Tags',
    items: ['[TODO]', '[INFO]', '[WARN]', '[ERROR]', '[DEBUG]', '[NOTE]', '[FIXME]', '[BUG]'],
  },
]

export interface WidthSampleItem {
  id: 'default' | 'narrow' | 'slim'
  labelKey: 'specimen.widthDefault' | 'specimen.widthNarrow' | 'specimen.widthSlim'
  units: number
  ratio: number
}

export const WIDTH_SAMPLES: readonly WidthSampleItem[] = [
  { id: 'default', labelKey: 'specimen.widthDefault', units: 600, ratio: 1 },
  { id: 'narrow', labelKey: 'specimen.widthNarrow', units: 550, ratio: 550 / 600 },
  { id: 'slim', labelKey: 'specimen.widthSlim', units: 500, ratio: 500 / 600 },
]

export interface CreditLink {
  name: string
  url: string
}

export const FOOTER_INSPIRED_BY: readonly CreditLink[] = [
  { name: 'JetBrains Mono', url: 'https://www.jetbrains.com/lp/mono/' },
  { name: 'Fira Code', url: 'https://github.com/tonsky/FiraCode' },
  { name: 'Cascadia Code', url: 'https://github.com/microsoft/cascadia-code' },
  { name: 'Commit Mono', url: 'https://commitmono.com' },
  { name: 'Iosevka', url: 'https://typeof.net/Iosevka/' },
  { name: 'Monaspace', url: 'https://monaspace.githubnext.com' },
  { name: 'Monolisa', url: 'https://www.monolisa.dev' },
  { name: 'Recursive', url: 'https://www.recursive.design' },
  { name: 'Victor Mono', url: 'https://rubjo.github.io/victor-mono/' },
]

export const FOOTER_BUILT_WITH: readonly CreditLink[] = [
  { name: 'SolidJS 2', url: 'https://www.solidjs.com' },
  { name: 'brace-ui', url: 'https://brace-ui.subf.dev' },
  { name: 'solid-file-router', url: 'https://github.com/subframe7536/solid-file-router' },
  { name: 'UnoCSS', url: 'https://unocss.dev' },
  { name: '@solid-primitives/i18n', url: 'https://github.com/solidjs-community/solid-primitives' },
  { name: 'Nerd Fonts', url: 'https://github.com/ryanoasis/nerd-fonts' },
  { name: 'fontTools', url: 'https://github.com/fonttools/fonttools' },
  { name: 'gftools', url: 'https://github.com/googlefonts/gftools' },
]

export interface ArrowPreset {
  id: string
  label: string
  make: (stretch: number) => string
}

export const ARROW_PRESETS: readonly ArrowPreset[] = [
  { id: 'single-r', label: 'Single right', make: (n) => `${'-'.repeat(n)}>` },
  { id: 'double-r', label: 'Double right', make: (n) => `${'='.repeat(n)}>` },
  { id: 'single-bi', label: 'Bidirectional', make: (n) => `<${'-'.repeat(n)}>` },
  { id: 'double-bi', label: 'Double bi', make: (n) => `<${'='.repeat(n)}>` },
  { id: 'wave', label: 'Wavy stream', make: (n) => `~${'~'.repeat(n)}>` },
  { id: 'wave-bi', label: 'Wavy bi', make: (n) => `<${'~'.repeat(n)}>` },
  { id: 'pipe-r', label: 'Pipe right', make: (n) => `${'-'.repeat(Math.max(1, Math.floor(n / 2)))}|${'-'.repeat(Math.max(1, Math.ceil(n / 2)))}>` },
  { id: 'pipe-d', label: 'Double pipe', make: (n) => `${'='.repeat(Math.max(1, Math.floor(n / 2)))}|${'='.repeat(Math.max(1, Math.ceil(n / 2)))}>` },
  { id: 'triangle-r', label: 'Triangle right', make: () => '|||>' },
  { id: 'triangle-l', label: 'Triangle left', make: () => '<|||' },
  { id: 'map', label: 'Maps to', make: (n) => `|${'-'.repeat(n)}>` },
  { id: 'single-l', label: 'Single left', make: (n) => `<${'-'.repeat(n)}` },
  { id: 'double-l', label: 'Double left', make: (n) => `<${'='.repeat(n)}` },
  { id: 'pipe-bi', label: 'Pipe bi', make: (n) => `<${'-'.repeat(Math.max(1, Math.floor(n / 2)))}|${'-'.repeat(Math.max(1, Math.ceil(n / 2)))}>` },
  { id: 'reverse', label: 'Reverse bar', make: (n) => `${'-'.repeat(n)}|` },
  { id: 'tilde-line', label: 'Tilde line', make: (n) => `~${'~'.repeat(n + 1)}` },
]

export const PLAYGROUND_SAMPLES: readonly CodeSample[] = [
  {
    id: 'ts',
    label: 'TypeScript',
    filename: 'agent.ts',
    code: `// [TRACE] bootstrapping agent runtime
// [DEBUG] connected to local font bridge 0xFF
// [INFO]  variable axis wght = 100..800
// [WARN]  narrow width active (550u)
// [ERROR] fallback glyph requested -> retry
// [TODO]  plug in in-browser processor (#906)
// [NOTE]  all tags support calt + ss03 case-insensitive
export const runAgent = async (prompt: string) => {
  const score = (v: number) => (v >= 0.85 ? "ready" : "retry");
  const result = await invoke({ prompt, temperature: 0.2 });

  if (result !== null && result.status === 200) {
    return { tag: score(result.confidence), flow: "smooth" };
  }
  return { tag: "fallback", note: "0xA12 -> retry" };
};`,
  },
  {
    id: 'rust',
    label: 'Rust',
    filename: 'glyph.rs',
    code: `#[derive(Debug)]
struct Cell { width: u16, rounded: bool }

fn align_cjk(latin: &Cell) -> u16 {
    let ratio = if latin.width == 600 { 2 } else { 2 };
    match ratio {
        2 => latin.width * 2, // 1200u exact 2:1
        _ => unreachable!(),
    }
}`,
  },
  {
    id: 'markdown',
    label: 'Markdown',
    filename: 'NOTES.md',
    code: `# Maple Mono — Agent Notes

> Calm, rounded monospace for **prompts**, **plans**, and **code** -> \`v8.0\`

## Checklist
- [x] Smart ligatures: \`===\`, \`!==\`, \`=>\`, \`>>=\`, \`-|>\`
- [x] Normalizable symbols: \`@agent\`, \`$HOME\`, \`&\`, \`%\`, \`Q\`, \`0\` (port \`8070\`)
- [ ] [TODO] Enable browser font builder ([#906](https://github.com/subframe7536/maple-font/issues/906))

| Variant | Width | Best For                        | Status |
| ------- | ----- | ------------------------------- | ------ |
| Default | 600u  | Expressive coding & reading     | Ready  |
| Narrow  | 550u  | Dense diffs & split terminals   | Ready  |
| Slim    | 500u  | Wide tables & compact logs      | Ready  |`,
  },
  {
    id: 'custom',
    label: 'Type Yourself',
    filename: 'scratch.txt',
    code: `Type anything here to test Maple Mono live!

Ligatures:   => -> <- <=> === !== >= <= >>= ->> || && ??
Arrows:      |----->  <===|===|===>  <------->  ~~~~~~~~~~~>
Tags:        [TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]
Normalized:  @agent  $HOME  &  %  Q  0xA12  8070
Characters:  a g i l r 7 Z z f u y ? . , ;  |  []  {}
Digits:      0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ`,
  },
]

export interface CjkRow {
  code: string
  label: string
  cells: readonly string[]
  isPair?: boolean
  source?: string
  sourceUrl?: string
}

// 24 double-width cells per row (identical across mobile and desktop).
export const CJK_ALIGNMENT_ROWS: readonly CjkRow[] = [
  {
    code: 'EN',
    label: 'English',
    isPair: true,
    cells: [
      'Go', 'od', ' t', 'yp', 'og', 'ra', 'ph', 'y ', 're', 'ad', 's ', 'ea', 'si', 'ly',
      ' a', 'nd', ' k', 'ee', 'ps', ' c', 'od', 'e ', 'ca', 'lm',
    ],
    source: 'Maple Mono',
    sourceUrl: 'https://github.com/subframe7536/maple-font',
  },
  {
    code: 'CN',
    label: '简中',
    cells: [
      '优', '美', '的', '字', '体', '让', '阅', '读', '变', '得', '更', '加', '轻', '松',
      '，', '编', '写', '代', '码', '也', '更', '加', '从', '容',
    ],
    source: 'WenYuan Rounded SC',
    sourceUrl: 'https://github.com/takushun-wu/WenYuanFonts',
  },
  {
    code: 'TC',
    label: '繁中',
    cells: [
      '優', '美', '的', '字', '體', '讓', '閱', '讀', '變', '得', '更', '加', '輕', '鬆',
      '，', '編', '寫', '程', '式', '也', '更', '加', '從', '容',
    ],
    source: 'Chiron Go Round TC',
    sourceUrl: 'https://github.com/chiron-fonts/chiron-go-round-tc',
  },
  {
    code: 'JP',
    label: '日本語',
    cells: [
      'コ', 'ー', 'ド', 'も', '綺', '麗', 'に', '整', 'い', '、', '美', 'し', 'い', '書',
      '体', 'は', 'も', 'っ', 'と', '読', 'み', 'や', 'す', 'い',
    ],
    source: 'Resource Han Rounded JP',
    sourceUrl: 'https://github.com/CyanoHao/Resource-Han-Rounded',
  },
  {
    code: 'KR',
    label: '한국어',
    cells: [
      '아', '름', '다', '운', ' ', '글', '꼴', '은', ',', ' ', '읽', '기', '가', ' ',
      '편', '해', '요', '.', ' ', '코', '드', '가', ' ', '깔', '끔', '해', '요', '!',
    ],
    source: 'Chiron Go Round (KR)',
    sourceUrl: 'https://github.com/chiron-fonts/chiron-go-round-tc',
  },
  {
    code: 'SYM',
    label: 'Maple Mono',
    isPair: true,
    cells: [
      '1!', '2@', '3#', '4$', '5%', '6^', '7&', '8*', '9(', '0)', '_+', '{}', '[]', ';:',
      '<>', ',.', '?/', '-=', '+*', '()', '~`', ':"', '->', '=>',
    ],
    source: 'Maple Mono',
    sourceUrl: 'https://github.com/subframe7536/maple-font',
  },
]
