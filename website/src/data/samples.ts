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
- [x] In-browser font builder powered by WebAssembly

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

export const FOOTER_BASED_ON: CreditLink = {
  name: 'JetBrains Mono',
  url: 'https://www.jetbrains.com/lp/mono/',
}

export const FOOTER_INSPIRED_BY: readonly CreditLink[] = [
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
  { name: 'WenYuan Rounded SC', url: 'https://github.com/takushun-wu/WenYuanFonts' },
  { name: 'Chiron Go Round TC', url: 'https://github.com/chiron-fonts/chiron-go-round-tc' },
  { name: 'Resource Han Rounded JP', url: 'https://github.com/CyanoHao/Resource-Han-Rounded' },
  { name: 'Nerd Fonts', url: 'https://github.com/ryanoasis/nerd-fonts' },
  { name: 'fontTools', url: 'https://github.com/fonttools/fonttools' },
  { name: 'MuTsunTsai/fontoxide', url: 'https://github.com/MuTsunTsai/fontoxide' },
  { name: 'gftools', url: 'https://github.com/googlefonts/gftools' },
  { name: 'Solid.js', url: 'https://www.solidjs.com' },
  { name: 'UnoCSS', url: 'https://unocss.dev' },
  { name: 'Brace UI', url: 'https://github.com/subframe7536/brace-ui' },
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
// [TODO]  check retry backoff for rate limits (#128)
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
- [x] In-browser font builder powered by WebAssembly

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
      '아', '름', '다', '운', '  ', '글', '꼴', '은', '。', '읽', '기', '가', '  ', '편',
      '해', '요', '。', '코', '드', '  ', '깔', '끔', '해', '요',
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

export type InActionSceneId = 'agent' | 'editor' | 'terminal' | 'markdown' | 'diff'

export interface AgentToolCall {
  id: string
  tool: 'Read' | 'Edit' | 'Bash'
  target: string
  summary: string
  detail: string
}

export const IN_ACTION_AGENT_TOOL_CALLS: readonly AgentToolCall[] = [
  {
    id: 'read',
    tool: 'Read',
    target: 'src/components/dialog.tsx',
    summary: 'lines 42–64',
    detail: `42 | const onKeyDown = (ev: KeyboardEvent) => {
43 |   if (ev.key === "Escape" && open()) {
44 |     setOpen(false); // trigger focus was dropped to <body>
45 |   }
46 | };`,
  },
  {
    id: 'edit',
    tool: 'Edit',
    target: 'src/components/dialog.tsx',
    summary: '+7 -3',
    detail: `- if (ev.key === "Escape" && open()) setOpen(false);
+ if (ev.key === "Escape" && open()) {
+   ev.stopPropagation();
+   closeAndRestoreFocus();
+ }`,
  },
  {
    id: 'bash',
    tool: 'Bash',
    target: 'pnpm test dialog.focus.test.ts',
    summary: '14 passed (0.38s)',
    detail: `✓ restores trigger focus on Escape (18ms)
✓ restores trigger focus on backdrop click (12ms)
✓ skips detached trigger without throwing (9ms)`,
  },
]

export const IN_ACTION_AGENT_CODE = `# Fix Dialog focus restoration on Escape

- [x] Capture active trigger before opening
- [x] Restore focus on Escape & backdrop dismiss
- [x] Verify nested dialog focus tests

  Read  src/components/dialog.tsx (lines 42-64)
  Edit  src/components/dialog.tsx (+7 -3)
  Bash  pnpm test dialog.focus.test.ts

✓ 14 focus tests passed in 0.38s`

export const IN_ACTION_EDITOR_CODE = `// src/components/dialog.tsx — restore trigger focus on close
export interface DialogFocusGuard {
  trigger: HTMLElement | null;
  restore: () => void;
}

export const createDialogFocusGuard = (root: HTMLElement): DialogFocusGuard => {
  const trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;

  const restore = () => {
    if (trigger !== null && trigger.isConnected) {
      queueMicrotask(() => trigger.focus({ preventScroll: true }));
    }
  };

  root.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && ev.keyCode === 0x1B) restore();
  });
  return { trigger, restore };
};`

export const IN_ACTION_MARKDOWN_CODE = `# Dialog Focus Restoration

> Return focus to the invoking trigger when closing via \`Escape\` or backdrop click.

## Checklist
- [x] Capture \`document.activeElement\` before mount (\`!== null\`)
- [x] Guard detached triggers with \`trigger.isConnected\`
- [x] Restore focus with \`preventScroll: true\` -> no viewport jump

| Case           | Before       | After          | Time  |
| -------------- | ------------ | -------------- | ----- |
| Escape key     | \`<body>\`     | Trigger button | 18ms  |
| Backdrop click | \`<body>\`     | Trigger button | 12ms  |
| Nested dialog  | Parent lost  | Parent trigger | 21ms  |`

export interface DiffLine {
  kind: 'context' | 'del' | 'add'
  oldNum: string
  newNum: string
  text: string
}

export const IN_ACTION_DIFF_LINES: readonly DiffLine[] = [
  { kind: 'context', oldNum: '40', newNum: '40', text: 'const closeDialog = (reason: "escape" | "backdrop") => {' },
  { kind: 'del', oldNum: '41', newNum: '  ', text: '  if (!open()) return;' },
  { kind: 'del', oldNum: '42', newNum: '  ', text: '  setOpen(false); // drops focus to document.body' },
  { kind: 'add', oldNum: '  ', newNum: '41', text: '  if (!open()) return;' },
  { kind: 'add', oldNum: '  ', newNum: '42', text: '  const target = triggerRef;' },
  { kind: 'add', oldNum: '  ', newNum: '43', text: '  setOpen(false);' },
  { kind: 'add', oldNum: '  ', newNum: '44', text: '  if (target !== null && target.isConnected) {' },
  { kind: 'add', oldNum: '  ', newNum: '45', text: '    queueMicrotask(() => target.focus({ preventScroll: true }));' },
  { kind: 'add', oldNum: '  ', newNum: '46', text: '  }' },
  { kind: 'context', oldNum: '43', newNum: '47', text: '};' },
]

export type CjkSceneId = 'table' | 'terminal' | 'code' | 'punctuation'
export type CjkRegion = 'cn' | 'tc' | 'jp' | 'kr'

export interface CjkSceneSet {
  table: string
  terminal: string
  code: string
  punctuation: string
}

export const CJK_MIXED_SCENES: Record<CjkRegion, CjkSceneSet> = {
  cn: {
    table: `| Name     | Status  | Time  |
| -------- | ------- | ----- |
| 构建任务 | Success | 1.24s |
| 类型检查 | Passed  | 0.82s |
| Lint     | Passed  | 0.31s |`,
    terminal: `NAME          STATUS       TIME
构建任务      SUCCESS     1.24s
类型检查      PASSED      0.82s
Lint          PASSED      0.31s`,
    code: `// 获取当前用户的配置
const config = await loadConfig()

// 如果没有配置，则使用默认值
const width = config.width ?? 600`,
    punctuation: `「Maple Mono」是一款等宽字体。
（Hello World）[你好，世界]
￥100.00 / $100.00`,
  },
  tc: {
    table: `| Name     | Status  | Time  |
| -------- | ------- | ----- |
| 建置任務 | Success | 1.24s |
| 型別檢查 | Passed  | 0.82s |
| Lint     | Passed  | 0.31s |`,
    terminal: `NAME          STATUS       TIME
建置任務      SUCCESS     1.24s
型別檢查      PASSED      0.82s
Lint          PASSED      0.31s`,
    code: `// 取得目前使用者的設定
const config = await loadConfig()

// 若沒有設定，則使用預設值
const width = config.width ?? 600`,
    punctuation: `「Maple Mono」是一款等寬字型。
（Hello World）[你好，世界]
NT$100.00 / $100.00`,
  },
  jp: {
    table: `| Name     | Status  | Time  |
| -------- | ------- | ----- |
| ビルド   | Success | 1.24s |
| 型確認   | Passed  | 0.82s |
| Lint     | Passed  | 0.31s |`,
    terminal: `NAME          STATUS       TIME
ビルド        SUCCESS     1.24s
型確認        PASSED      0.82s
Lint          PASSED      0.31s`,
    code: `// 現在のユーザー設定を読み込む
const config = await loadConfig()

// 未設定なら既定値を使う
const width = config.width ?? 600`,
    punctuation: `「Maple Mono」は等幅フォントです。
（Hello World）[こんにちは]
¥100.00 / $100.00`,
  },
  kr: {
    table: `| Name     | Status  | Time  |
| -------- | ------- | ----- |
| 빌드작업 | Success | 1.24s |
| 타입검사 | Passed  | 0.82s |
| Lint     | Passed  | 0.31s |`,
    terminal: `NAME          STATUS       TIME
빌드작업      SUCCESS     1.24s
타입검사      PASSED      0.82s
Lint          PASSED      0.31s`,
    code: `// 현재 사용자 설정을 불러옵니다
const config = await loadConfig()

// 설정이 없으면 기본값을 사용합니다
const width = config.width ?? 600`,
    punctuation: `「Maple Mono」는 고정폭 글꼴입니다.
（Hello World）[안녕하세요]
₩100.00 / $100.00`,
  },
}

export interface NfCatalogIcon {
  name: string
  glyph: string
  codepoint: string
  category: 'files' | 'git' | 'dev' | 'ui' | 'powerline'
}

export const NF_ICON_CATALOG: readonly NfCatalogIcon[] = [
  { name: 'folder', glyph: '\uea83', codepoint: 'U+EA83', category: 'files' },
  { name: 'folder-nf', glyph: '\uf07b', codepoint: 'U+F07B', category: 'files' },
  { name: 'folder-open', glyph: '\uf07c', codepoint: 'U+F07C', category: 'files' },
  { name: 'file-code', glyph: '\ueae9', codepoint: 'U+EAE9', category: 'files' },
  { name: 'file-text', glyph: '\uf15c', codepoint: 'U+F15C', category: 'files' },
  { name: 'lock', glyph: '\uf023', codepoint: 'U+F023', category: 'files' },
  { name: 'python', glyph: '\ue606', codepoint: 'U+E606', category: 'dev' },
  { name: 'markdown', glyph: '\ue609', codepoint: 'U+E609', category: 'dev' },
  { name: 'typescript', glyph: '\ue628', codepoint: 'U+E628', category: 'dev' },
  { name: 'rust', glyph: '\ue7a8', codepoint: 'U+E7A8', category: 'dev' },
  { name: 'json', glyph: '\ue60b', codepoint: 'U+E60B', category: 'dev' },
  { name: 'neovim', glyph: '\ue6ae', codepoint: 'U+E6AE', category: 'dev' },
  { name: 'docker', glyph: '\uf308', codepoint: 'U+F308', category: 'dev' },
  { name: 'terminal', glyph: '\uea85', codepoint: 'U+EA85', category: 'dev' },
  { name: 'git-branch', glyph: '\uea68', codepoint: 'U+EA68', category: 'git' },
  { name: 'git-branch-pl', glyph: '\ue0a0', codepoint: 'U+E0A0', category: 'git' },
  { name: 'github', glyph: '\uea84', codepoint: 'U+EA84', category: 'git' },
  { name: 'check', glyph: '\uf00c', codepoint: 'U+F00C', category: 'ui' },
  { name: 'error', glyph: '\uea87', codepoint: 'U+EA87', category: 'ui' },
  { name: 'warning', glyph: '\uea6c', codepoint: 'U+EA6C', category: 'ui' },
  { name: 'info', glyph: '\uea74', codepoint: 'U+EA74', category: 'ui' },
  { name: 'search', glyph: '\uf002', codepoint: 'U+F002', category: 'ui' },
  { name: 'settings', glyph: '\uf013', codepoint: 'U+F013', category: 'ui' },
  { name: 'clock', glyph: '\uf017', codepoint: 'U+F017', category: 'ui' },
  { name: 'star', glyph: '\uf005', codepoint: 'U+F005', category: 'ui' },
  { name: 'linux', glyph: '\uf17c', codepoint: 'U+F17C', category: 'dev' },
  { name: 'apple', glyph: '\uf179', codepoint: 'U+F179', category: 'dev' },
  { name: 'windows', glyph: '\uf17a', codepoint: 'U+F17A', category: 'dev' },
  { name: 'pl-right', glyph: '\ue0b0', codepoint: 'U+E0B0', category: 'powerline' },
  { name: 'pl-left', glyph: '\ue0b2', codepoint: 'U+E0B2', category: 'powerline' },
  { name: 'pl-round-r', glyph: '\ue0b4', codepoint: 'U+E0B4', category: 'powerline' },
  { name: 'pl-round-l', glyph: '\ue0b6', codepoint: 'U+E0B6', category: 'powerline' },
]

export const PLAYGROUND_LOCALIZED_SAMPLES: Record<string, string> = {
  en: `# Maple Mono

> Rounded monospace for code, terminals, and AI notes.

## Checklist

- [x] Smooth reading rhythm with clear 0 / O and 1 / I / l
- [x] Smart ligatures => -> <- <=> === !== >= <= >>= ->>
- [ ] Review tags: [TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## Specimens

- Arrows:   |----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- Symbols:  @agent  $HOME  &  %  Q  0xA12  8070  || && ??
- Letters:  a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- Digits:   0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## Variants

| Width   | Units | Best For                    |
| ------- | ----- | --------------------------- |
| Default | 600u  | Daily coding & prose notes  |
| Narrow  | 550u  | Split editors & diffs       |
| Slim    | 500u  | Dense terminals & wide logs |

\`\`\`ts
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
\`\`\``,
  'zh-CN': `# Maple Mono

> 为代码、终端与 AI 对话设计的圆角等宽字体。

## 检查清单

- [x] 清晰辨识：0 / O、1 / I / l 与 rn / m
- [x] 智能连字：=> -> <- <=> === !== >= <= >>= ->>
- [ ] 状态标签：[TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## 字形样例

- 箭头：|----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 符号：@agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 字母：a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 数字：0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## 字宽变体

| 字宽 | 单位 | 适用场景           |
| ---- | ---- | ------------------ |
| 标准 | 600u | 日常编码与文档写作 |
| 紧凑 | 550u | 分屏编辑与代码对比 |
| 超窄 | 500u | 密集终端与宽表日志 |

\`\`\`ts
// 校验输入并输出对齐状态
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
\`\`\``,
  'zh-TW': `# Maple Mono

> 為程式碼、終端機與 AI 對話設計的圓角等寬字型。

## 檢查清單

- [x] 清晰辨識：0 / O、1 / I / l 與 rn / m
- [x] 智慧連字：=> -> <- <=> === !== >= <= >>= ->>
- [ ] 狀態標籤：[TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## 字形範例

- 箭頭：|----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 符號：@agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 字母：a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 數字：0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## 字寬變體

| 字寬 | 單位 | 適用場景           |
| ---- | ---- | ------------------ |
| 標準 | 600u | 日常編碼與文件寫作 |
| 緊湊 | 550u | 分割編輯與差異比對 |
| 超窄 | 500u | 密集終端與寬表日誌 |

\`\`\`ts
// 驗證輸入並輸出對齊狀態
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
\`\`\``,
  ja: `# Maple Mono

> コード・ターミナル・AI 対話のための丸みのある等幅フォント。

## チェックリスト

- [x] 明瞭な識別：0 / O、1 / I / l と rn / m
- [x] リガチャ：=> -> <- <=> === !== >= <= >>= ->>
- [ ] タグ：[TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## サンプル

- 矢印：|----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 記号：@agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 文字：a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 数字：0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## バリアント

| 字幅 | 単位 | 適した用途       |
| ---- | ---- | ---------------- |
| 標準 | 600u | 日常開発と文書   |
| 狭い | 550u | 分割編集と差分   |
| 極細 | 500u | 端末とワイドログ |

\`\`\`ts
// 入力を検証して整列状態を出力
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
\`\`\``,
  ko: `# Maple Mono

> 코드·터미널·AI 대화를 위한 둥근 고정폭 글꼴.

## 체크리스트

- [x] 문자 구별: 0 / O, 1 / I / l, rn / m
- [x] 합자: => -> <- <=> === !== >= <= >>= ->>
- [ ] 태그: [TODO] [INFO] [WARN] [ERROR] [NOTE] [DEBUG]

## 샘플

- 화살표: |----->  <===|===|===>  <------->  ~~~~~~~~~~~>
- 기호:   @agent  $HOME  &  %  Q  0xA12  8070  || && ??
- 문자:   a g i l r 7 Z z f u y ? . , ;  |  []  {}  rn m
- 숫자:   0123456789  ABCDEFGHIJKLMNOPQRSTUVWXYZ

## 너비 변형

| 너비 | 단위 | 추천 용도          |
| ---- | ---- | ------------------ |
| 표준 | 600u | 일상 코딩과 문서   |
| 좁게 | 550u | 분할 편집과 비교   |
| 슬림 | 500u | 터미널과 넓은 로그 |

\`\`\`ts
// 입력을 검증하고 정렬 상태를 출력
const ready = (name: string) => name !== '' && name.length >= 2;
const status = ready('maple') ? 'smooth' : 'retry';
\`\`\``,
}

export type PlaygroundTextPresetId = 'markdown' | 'math' | 'code' | 'features' | 'custom'

export const PLAYGROUND_TEXT_PRESETS: Record<Exclude<PlaygroundTextPresetId, 'markdown' | 'custom'>, string> = {
  math: `// Calculus, Algebra & Analysis
f(x) = ∫₀^∞ e^(−t²) dt = √π / 2 ≈ 0.886226925
E = mc²   a² + b² = c²   e^(iπ) + 1 = 0
∑(i=1..n) i = n(n + 1) / 2   ∏(k=1..n) k = n!
Δx → 0 : ∂f/∂x = lim (f(x + h) − f(x)) / h

// Logic & Set Theory
∀ε > 0, ∃δ > 0 : |x − x₀| < δ ⇒ |f(x) − L| < ε
A ⊆ B ⇔ (∀x ∈ A → x ∈ B) ∧ (A ∪ ∅ = A) ∧ (A ∩ B ≠ ∅)
(p ∧ q) ∨ ¬r ⇔ ¬(¬p ∨ ¬q) ∨ ¬r   ∴ x ≅ y ∼ z
⟨u, v⟩ = ∑ uᵢ·vᵢ   ‖v‖ = √⟨v, v⟩   ⌊x⌋ ≤ x ≤ ⌈x⌉

// Greek & Symbols
α β γ δ ε ζ η θ λ μ π ρ σ τ φ ω  Δ Λ Π Σ Φ Ω
± ∓ × ÷ · ° ′ ″ ‴ ∞ ∝ ⊕ ⊗ ∠ ⊥ ∥ ½ ¼ ¾  ⁰¹²³⁴⁵⁶⁷⁸⁹  ₀₁₂₃₄₅₆₇₈₉

// Code Operators & Comparisons (toggle calt / cv63 / cv64 / ss01 / ss02 / ss09 / ss10)
x <= y <= z   a >= b >= c   u == v   u === v   p != q   p !== r
α ~= β   α =~ β   α !~ β   0xFF >> 2   0b1010 >>> 1   flags |= 0x0F`,

  code: `// [TRACE] bootstrapping font pipeline
// [DEBUG] connected to wasm bridge 0xA12 (port 8070)
// [INFO]  variable axis wght = 100..800, width = 600u
// [WARN]  fallback glyph requested -> retry
// [ERROR] invalid range: start >= end || len === 0
// [TODO]  verify escape sequences: \\\\ \\n \\t \\' \\" \\.
// [NOTE]  status tags support calt + ss03 case-insensitive

@Log({ level: 'info' })
export const evaluatePipeline = async (input: string, limit = 0.85) => {
  const __internal = input.trim().replaceAll(\`\\r\\n\`, \`\\n\`);
  const score = (v: number): string => (v >= limit && v !== 0 ? 'ready' : 'retry');
  const query = { user: '@agent', path: '$HOME/maple', ratio: '100% & Q' };

  const result = __internal |> parse >>= normalize ->> format;
  if (result === null || result?.status != 200) {
    return { ok: false, tag: 'fallback', flags: 0b1010 >> 1, query };
  }

  return { ok: true, tag: score(result.confidence), check: 'agilr7Zzfuy?.,; | [] {}' };
};`,

  features: `=== Core ===
calt : => !== === == != <= >= -> <- <=> |> <| <|> // /* */ <!-- --> [TODO]
zero : 0 00 0xA12 1024 8070 0123456789 ⁰ ₀

=== Character Variants (cv01-cv13, cv61-cv69) ===
cv01 : $ % & && &&& @ ~@ Q <=< >=> <!-- <#-- <!----> => <== ==> <=> <==> <=| |=> <-| |-> <- -> <-- --> <-< >-> <-> <=== ===> <--- --->
cv02 : a  alpha data map
cv03 : i  init item index
cv04 : l 1 ¹ ₁  list loop label 1024
cv05 : g  glyph grid arg
cv06 : i  index info if
cv07 : J Ј  JSON Java join
cv08 : r  return run ref
cv09 : 7 ⁷ ₇  70 7536 17
cv10 : Z z  zero zone size
cv11 : f  fn float for
cv12 : u  use unit null
cv13 : Y y у ў  yield type sync
cv61 : , ; ;; ;;; ;  a, b; c, d;;
cv62 : ? ?? ??? ¿ ?: :? :?> ?. .? #?
cv63 : <=  a <= b
cv64 : <= >=  x <= y >= z
cv65 : & && &&&  A & B && C
cv66 : |> <| <|> ||> <|| |||> <|||
cv67 : | || ||| _|_ |- -| |- ||- |= |== |=== ||=|
cv68 : ===  a === b
cv69 : @ ~@  @Log @user

=== Italic Only (enable Italic preview: cv31-cv47) ===
cv31 : a  alpha class
cv32 : f ff  function flow
cv33 : i j  import json
cv34 : k  key kind
cv35 : l  let label
cv36 : x х  export next
cv37 : y у ў  yield async
cv38 : g  glyph arg
cv39 : i  item init
cv40 : J Ј  JSON Java
cv41 : r  return ref
cv42 : 7 ⁷ ₇  70 7536
cv43 : Z z  zone size
cv44 : f ff  for fn
cv45 : u  use null
cv46 : l 1 ¹ ₁  local list 1024
cv47 : f ff  flow final

=== CJK Punctuation (cv95-cv99) ===
cv95 : ⅠⅡⅫ  ⅰⅱⅻ  ⓪①⑳  ⑴⑵⒇  ⒈⒉⒛  ⒜⒝⒵  ⒶⒷⓏ  ⓐⓑⓩ  ⓿⓫⓴  ⓵⓶⓾  ➊➋➓  ㉈㉉㉏
cv96 : “ ” ‘ ’  “quotes” ‘single’
cv97 : …  a…b
cv98 : —  a—b
cv99 : 、 。 ！ ， ： ； ？

=== Stylistic Sets (ss01-ss13) ===
ss01 : == === != !== =/=
ss02 : <= >=
ss03 : [trace] [debug] [info] [warn] [error] [fatal] [todo] [fixme] [note] [hack] [mark] [eror] [warning] [erro] [dbug] [crit] [alert] [success] [tracing] [critical] [bug] [review]
ss04 : __ #__ __init__
ss05 : \\\\ \\^ \\$ \\" \\' \\\` \\. \\* \\+ \\( \\) \\[ \\] \\{ \\} \\| \\/ \\? \\??
ss06 : Cl al cl el il ll tl ul xl all ell ill ull ff tt  (italic only)
ss07 : >> >>>  a >> b >>> c
ss08 : <<- >>- <<= >>= -<< ->> =<< =>>
ss09 : ~=  a ~= b
ss10 : =~ !~  a =~ b !~ c
ss11 : |= ||= /= //= ^= &= &&= ?= ??=
ss12 : Д Л Ф в г д ж з и й ѝ к л п т ц ш щ ь ъ ю  (Bulgarian Cyrillic)
ss13 : б г д п т  (Serbian Cyrillic)`,
}

export interface ChoosePreviewLocaleSample {
  agent: string
  agentPromptPlaceholder: string
  agentStatusHint: string
  markdown: string
  code: string
  terminal: string
}

export const CHOOSE_PREVIEW_SAMPLES: Record<'none' | CjkRegion, ChoosePreviewLocaleSample> = {
  none: {
    agent: `› Closing Dialog with Escape drops focus to <body>.
  Also fix the dark-mode flash on first paint.

• Explored
  └ Search onKeyDown.*Escape in src/ (3 matches)
  └ Read src/components/ui/Dialog.tsx (lines 38-64)
  └ Read src/hooks/use-theme.tsx (lines 1-42)

• Edited src/components/ui/Dialog.tsx (+6 -2)
  42 - if (ev.key === "Escape" && open()) setOpen(false);
  42 + if (ev.key === "Escape" && open()) {
  43 +   ev.stopPropagation();
  44 +   setOpen(false);
  45 +   queueMicrotask(() => opener?.focus());
  46 + }

• Edited src/components/Document.tsx (+4 -0)
  18 + <script>{themeInitScript}</script>

• Ran pnpm run typecheck && pnpm test dialog.focus.test.ts
  └ ✓ typecheck passed (0 errors · 0.62s)
  └ ✓ restores trigger focus on Escape (18ms)
  └ ✓ 14 passed · 0 failed (0.38s)

• Fixed focus restore & inlined initial theme script.
─ Worked for 6s ────────────────────────────────────`,
    agentPromptPlaceholder: 'Summarize recent commits or ask a follow-up',
    agentStatusHint: 'gpt-6.3-astra max · 84% context left · ? shortcuts',
    markdown: `# Maple Mono v8 Preview

A **rounded** monospace font for \`code\`, terminals, and [notes](https://font.subf.dev).
Designed with *smooth curves*, smart ligatures, and **2:1** CJK grid alignment.

> Tip: Compare \`!==\`, \`===\`, \`=>\`, and \`->\` inside real docs.
> Symbols stay legible: \`@agent\`, \`$HOME\`, \`&\`, \`%\`, \`Q\`, \`0xA12\`.

## Release Checklist
- Verify variable weights from \`100\` to \`800\`
- Check Nerd Font icons alongside branch names
- [x] Validate \`zero\`, \`cv01\`, and \`ss01\` alternates
- [ ] Confirm offline bundle sizes before release

### CJK Width Alignment
| Variant | Width | Sample Text      | Note        |
| ------- | ----- | ---------------- | ----------- |
| Normal  | 600u  | 你好，世界！     | 2:1 exact   |
| Narrow  | 550u  | こんにちは世界！ | split panes |
| Slim    | 500u  | 안녕하세요!      | wide logs   |

\`\`\`ts
export const ready = (lang: string) =>
  lang !== "" && lang.length >= 2 ? "smooth => ok" : "retry";
\`\`\`

---
1. Open **Playground** for custom builds · 2. Pick a release ZIP.`,
    code: `// Cache & retry helper (@agent $HOME & % Q — 0xA12 / 8070)
export interface FetchOptions {
  retries?: number;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT = 8070;

export async function loadGlyphBundle(url: string, opts: FetchOptions = {}) {
  const limit = opts.retries ?? 3;
  const timeout = opts.timeoutMs ?? DEFAULT_TIMEOUT;

  for (let attempt = 1; attempt <= limit; attempt += 1) {
    if (url === "" || attempt > limit) break;
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(timeout) });
      if (res.status === 200 && res.headers.get("content-type") !== null) {
        const buf = await res.arrayBuffer();
        return { bytes: buf.byteLength, tag: "alpha => ready", cached: false };
      }
    } catch {
      if (attempt === limit) throw new Error(\`failed after \${limit} tries\`);
    }
  }
  return { bytes: 0, tag: "fallback", cached: true };
}`,
    terminal: `subf in maple-font on variable
❯ git status --short --branch
## variable...origin/variable [ahead 2]
M  src/components/ui/Dialog.tsx
A  src/components/ui/Dialog.focus.test.ts
M  src/hooks/use-theme.tsx
M  documentation/accessibility.md
?? notes/v8-checklist.md

❯ git diff --stat HEAD~1
 src/components/ui/Dialog.tsx       | 14 ++++++++---
 src/hooks/use-theme.tsx            |  9 +++++--
 documentation/accessibility.md     |  6 +++--
 3 files changed, 22 insertions(+), 7 deletions(-)

❯ pnpm run typecheck && pnpm test
✓ tsrs --noEmit --fast (0 errors · 0.61s)
✓ dialog.focus.test.ts (6 tests · 42ms)
✓ font-config.test.ts (8 tests · 19ms)
● Test Files 2 passed (2) · Tests 14 passed (0.38s)

❯ pnpm exec vite build --base=/maple-font/
dist/client/assets/index-D9kL2p.js      312.86 kB │ gzip: 98.41 kB
dist/client/assets/choose-B4mN8x.js      64.12 kB │ gzip: 18.74 kB
dist/client/assets/index-C7qR1v.css      42.08 kB │ gzip:  8.52 kB
✓ built in 1.24s · prerendered 19 routes in 0.74s

exit 0 · total 2.34s · 0 warnings`,
  },
  cn: {
    agent: `› 按 Escape 关闭 Dialog 后焦点落回了 <body>，
  同时排查深色模式下首屏加载的短暂闪白。

• Explored
  └ Search onKeyDown.*Escape (命中 3 处)
  └ Read src/components/ui/Dialog.tsx (第 38-64 行)
  └ Read src/hooks/use-theme.tsx (第 1-42 行)

• Edited src/components/ui/Dialog.tsx (+6 -2)
  42 - if (ev.key === "Escape" && open()) setOpen(false);
  42 + if (ev.key === "Escape" && open()) {
  43 +   ev.stopPropagation();
  44 +   setOpen(false);
  45 +   queueMicrotask(() => opener?.focus());
  46 + }

• Edited src/components/Document.tsx (+4 -0)
  18 + <script>{themeInitScript}</script>

• Ran pnpm run typecheck && pnpm test dialog.focus.test.ts
  └ ✓ 类型检查通过 (0 错误 · 0.62s)
  └ ✓ 按 Escape 后恢复触发元素焦点 (18ms)
  └ ✓ 14 项通过 · 0 项失败 (0.38s)

• 已修复焦点回退并内联首屏主题脚本，19 条路由无闪烁。
─ 已工作 6s ────────────────────────────────────────`,
    agentPromptPlaceholder: '输入指令，或继续追问当前改动…',
    agentStatusHint: 'gpt-6.3-astra max · 剩余上下文 84% · ? 快捷键',
    markdown: `# Maple Mono v8 排版预览

一款面向\`代码\`、终端与 [文档笔记](https://font.subf.dev) 的**圆角等宽字体**。
兼顾*手写斜体*、智能连字与严格的 **2:1** 中英文等宽对齐。

> 提示：在真实文档中观察 \`!==\`、\`===\`、\`=>\` 与 \`->\` 的连字效果。
> 易混符号清晰可辨：\`@agent\`、\`$HOME\`、\`&\`、\`%\`、\`Q\`、\`0xA12\`。

## 发布检查清单
- 校验 \`100\` 到 \`800\` 可变字重渲染
- 检查 Nerd Font 图标与分支名基线对齐
- [x] 验证 \`zero\`、\`cv01\` 与 \`ss01\` 字形变体
- [ ] 发布前确认各格式压缩包体积

### 中英文宽度对齐表
| 字宽 | 单位 | 混排样例             | 适用场景     |
| ---- | ---- | -------------------- | ------------ |
| 标准 | 600u | 你好，世界！2:1 对齐 | 日常编程文档 |
| 较窄 | 550u | 分屏对比与代码审查   | 笔记本小屏   |
| 紧凑 | 500u | 终端日志与表格输出   | 长行监控输出 |

\`\`\`ts
export const ready = (lang: string) =>
  lang !== "" && lang.length >= 2 ? "平滑 => 就绪" : "重试";
\`\`\`

---
1. 自定义特性请前往 **Playground** · 2. 标准版可直接下载 ZIP。`,
    code: `// 字体子集加载与重试工具 (@agent $HOME & % Q — 0xA12 / 8070)
export interface FetchOptions {
  retries?: number;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT = 8070;

export async function loadGlyphBundle(url: string, opts: FetchOptions = {}) {
  const limit = opts.retries ?? 3;
  const timeout = opts.timeoutMs ?? DEFAULT_TIMEOUT;

  for (let attempt = 1; attempt <= limit; attempt += 1) {
    if (url === "" || attempt > limit) break;
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(timeout) });
      if (res.status === 200 && res.headers.get("content-type") !== null) {
        const buf = await res.arrayBuffer();
        return { bytes: buf.byteLength, tag: "alpha => 就绪", cached: false };
      }
    } catch {
      if (attempt === limit) throw new Error(\`重试 \${limit} 次后仍失败\`);
    }
  }
  return { bytes: 0, tag: "回退默认字体", cached: true };
}`,
    terminal: `subf in maple-font on variable
❯ git status --short --branch
## variable...origin/variable [领先 2 个提交]
M  src/components/ui/Dialog.tsx
A  src/components/ui/Dialog.focus.test.ts
M  src/hooks/use-theme.tsx
M  documentation/accessibility.md
?? notes/v8-checklist.md

❯ git diff --stat HEAD~1
 src/components/ui/Dialog.tsx       | 14 ++++++++---
 src/hooks/use-theme.tsx            |  9 +++++--
 documentation/accessibility.md     |  6 +++--
 3 files changed, 22 insertions(+), 7 deletions(-)  // 焦点修复

❯ pnpm run typecheck && pnpm test
✓ tsrs --noEmit --fast (0 错误 · 0.61s)
✓ dialog.focus.test.ts (6 项用例 · 42ms)
✓ font-config.test.ts (8 项用例 · 19ms)
● 测试文件 2/2 通过 · 共 14 项通过 (0.38s)

❯ pnpm exec vite build --base=/maple-font/
dist/client/assets/index-D9kL2p.js      312.86 kB │ gzip: 98.41 kB
dist/client/assets/choose-B4mN8x.js      64.12 kB │ gzip: 18.74 kB
dist/client/assets/index-C7qR1v.css      42.08 kB │ gzip:  8.52 kB
✓ 构建耗时 1.24s · 已预渲染 19 条路由 (0.74s)

exit 0 · 总耗时 2.34s · 0 警告`,
  },
  tc: {
    agent: `› 按 Escape 關閉 Dialog 後焦點落回了 <body>，
  同時排查深色模式下首屏載入的短暫閃白。

• Explored
  └ Search onKeyDown.*Escape (命中 3 處)
  └ Read src/components/ui/Dialog.tsx (第 38-64 行)
  └ Read src/hooks/use-theme.tsx (第 1-42 行)

• Edited src/components/ui/Dialog.tsx (+6 -2)
  42 - if (ev.key === "Escape" && open()) setOpen(false);
  42 + if (ev.key === "Escape" && open()) {
  43 +   ev.stopPropagation();
  44 +   setOpen(false);
  45 +   queueMicrotask(() => opener?.focus());
  46 + }

• Edited src/components/Document.tsx (+4 -0)
  18 + <script>{themeInitScript}</script>

• Ran pnpm run typecheck && pnpm test dialog.focus.test.ts
  └ ✓ 型別檢查通過 (0 錯誤 · 0.62s)
  └ ✓ 按 Escape 後恢復觸發元素焦點 (18ms)
  └ ✓ 14 項通過 · 0 項失敗 (0.38s)

• 已修復焦點回退並內聯首屏主題腳本，19 條路由無閃爍。
─ 已工作 6s ────────────────────────────────────────`,
    agentPromptPlaceholder: '輸入指令，或繼續追問目前改動…',
    agentStatusHint: 'gpt-6.3-astra max · 剩餘上下文 84% · ? 快捷鍵',
    markdown: `# Maple Mono v8 排版預覽

一款面向\`程式碼\`、終端機與 [文件筆記](https://font.subf.dev) 的**圓角等寬字型**。
兼顧*手寫斜體*、智慧連字與嚴格的 **2:1** 中英文等寬對齊。

> 提示：在真實文件中觀察 \`!==\`、\`===\`、\`=>\` 與 \`->\` 的連字效果。
> 易混符號清晰可辨：\`@agent\`、\`$HOME\`、\`&\`、\`%\`、\`Q\`、\`0xA12\`。

## 發布檢查清單
- 校驗 \`100\` 到 \`800\` 可變字重渲染
- 檢查 Nerd Font 圖示與分支名基線對齊
- [x] 驗證 \`zero\`、\`cv01\` 與 \`ss01\` 字形變體
- [ ] 發布前確認各格式壓縮檔體積

### 繁中寬度對齊表
| 字寬 | 單位 | 混排範例             | 適用情境     |
| ---- | ---- | -------------------- | ------------ |
| 標準 | 600u | 你好，世界！2:1 對齊 | 日常編程文件 |
| 較窄 | 550u | 分割對比與程式審查   | 筆電小螢幕   |
| 緊湊 | 500u | 終端日誌與表格輸出   | 長行監控輸出 |

\`\`\`ts
export const ready = (lang: string) =>
  lang !== "" && lang.length >= 2 ? "平滑 => 就緒" : "重試";
\`\`\`

---
1. 自訂特性請前往 **Playground** · 2. 標準版可直接下載 ZIP。`,
    code: `// 字型子集載入與重試工具 (@agent $HOME & % Q — 0xA12 / 8070)
export interface FetchOptions {
  retries?: number;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT = 8070;

export async function loadGlyphBundle(url: string, opts: FetchOptions = {}) {
  const limit = opts.retries ?? 3;
  const timeout = opts.timeoutMs ?? DEFAULT_TIMEOUT;

  for (let attempt = 1; attempt <= limit; attempt += 1) {
    if (url === "" || attempt > limit) break;
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(timeout) });
      if (res.status === 200 && res.headers.get("content-type") !== null) {
        const buf = await res.arrayBuffer();
        return { bytes: buf.byteLength, tag: "alpha => 就緒", cached: false };
      }
    } catch {
      if (attempt === limit) throw new Error(\`重試 \${limit} 次後仍失敗\`);
    }
  }
  return { bytes: 0, tag: "回退預設字型", cached: true };
}`,
    terminal: `subf in maple-font on variable
❯ git status --short --branch
## variable...origin/variable [領先 2 個提交]
M  src/components/ui/Dialog.tsx
A  src/components/ui/Dialog.focus.test.ts
M  src/hooks/use-theme.tsx
M  documentation/accessibility.md
?? notes/v8-checklist.md

❯ git diff --stat HEAD~1
 src/components/ui/Dialog.tsx       | 14 ++++++++---
 src/hooks/use-theme.tsx            |  9 +++++--
 documentation/accessibility.md     |  6 +++--
 3 files changed, 22 insertions(+), 7 deletions(-)  // 焦點修復

❯ pnpm run typecheck && pnpm test
✓ tsrs --noEmit --fast (0 錯誤 · 0.61s)
✓ dialog.focus.test.ts (6 項用例 · 42ms)
✓ font-config.test.ts (8 項用例 · 19ms)
● 測試檔案 2/2 通過 · 共 14 項通過 (0.38s)

❯ pnpm exec vite build --base=/maple-font/
dist/client/assets/index-D9kL2p.js      312.86 kB │ gzip: 98.41 kB
dist/client/assets/choose-B4mN8x.js      64.12 kB │ gzip: 18.74 kB
dist/client/assets/index-C7qR1v.css      42.08 kB │ gzip:  8.52 kB
✓ 建置耗時 1.24s · 已預渲染 19 條路由 (0.74s)

exit 0 · 總耗時 2.34s · 0 警告`,
  },
  jp: {
    agent: `› Escape で Dialog を閉じるとフォーカスが <body> に移ります。
  初回描画時のダークモードのちらつきも直してください。

• Explored
  └ Search onKeyDown.*Escape (3 件ヒット)
  └ Read src/components/ui/Dialog.tsx (38-64 行目)
  └ Read src/hooks/use-theme.tsx (1-42 行目)

• Edited src/components/ui/Dialog.tsx (+6 -2)
  42 - if (ev.key === "Escape" && open()) setOpen(false);
  42 + if (ev.key === "Escape" && open()) {
  43 +   ev.stopPropagation();
  44 +   setOpen(false);
  45 +   queueMicrotask(() => opener?.focus());
  46 + }

• Edited src/components/Document.tsx (+4 -0)
  18 + <script>{themeInitScript}</script>

• Ran pnpm run typecheck && pnpm test dialog.focus.test.ts
  └ ✓ 型チェック成功 (0 エラー · 0.62s)
  └ ✓ Escape 押下後にトリガーへフォーカス復帰 (18ms)
  └ ✓ 14 件成功 · 0 件失敗 (0.38s)

• フォーカス復帰を修正し、初期化スクリプトを埋め込みました。
─ 実行時間 6s ──────────────────────────────────────`,
    agentPromptPlaceholder: '指示を入力するか、続けて質問…',
    agentStatusHint: 'gpt-6.3-astra max · 残りコンテキスト 84% · ? 操作',
    markdown: `# Maple Mono v8 プレビュー

\`コード\`・ターミナル・[ノート](https://font.subf.dev)向けの**丸みのある等幅フォント**。
*筆記体イタリック*・スマートリガチャ・厳密な **2:1** 和欧整列に対応。

> ヒント：\`!==\`・\`===\`・\`=>\`・\`->\` のリガチャを実文書で確認。
> 紛らわしい記号も明瞭：\`@agent\`、\`$HOME\`、\`&\`、\`%\`、\`Q\`、\`0xA12\`。

## リリース確認リスト
- \`100\`〜\`800\` 可変ウェイトの描画を確認
- Nerd Font アイコンとブランチ名の高さを調整
- [x] \`zero\`・\`cv01\`・\`ss01\` 字形を検証
- [ ] 配布前のアーカイブサイズを確認

### 和欧 等幅整列テーブル
| 字幅 | 単位 | 混植サンプル         | 推奨用途     |
| ---- | ---- | -------------------- | ------------ |
| 標準 | 600u | こんにちは世界！2:1  | 日常のコード |
| 狭め | 550u | 分割画面・差分比較   | ノート PC 用 |
| 細め | 500u | ログ監視と表の表示   | 横長出力向け |

\`\`\`ts
export const ready = (lang: string) =>
  lang !== "" && lang.length >= 2 ? "快適 => 準備完了" : "再試行";
\`\`\`

---
1. カスタム版は **Playground** へ · 2. 標準版は ZIP を直接取得。`,
    code: `// フォントサブセット読み込み (@agent $HOME & % Q — 0xA12 / 8070)
export interface FetchOptions {
  retries?: number;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT = 8070;

export async function loadGlyphBundle(url: string, opts: FetchOptions = {}) {
  const limit = opts.retries ?? 3;
  const timeout = opts.timeoutMs ?? DEFAULT_TIMEOUT;

  for (let attempt = 1; attempt <= limit; attempt += 1) {
    if (url === "" || attempt > limit) break;
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(timeout) });
      if (res.status === 200 && res.headers.get("content-type") !== null) {
        const buf = await res.arrayBuffer();
        return { bytes: buf.byteLength, tag: "alpha => 準備完了", cached: false };
      }
    } catch {
      if (attempt === limit) throw new Error(\`\${limit} 回試行しましたが失敗\`);
    }
  }
  return { bytes: 0, tag: "代替フォント使用", cached: true };
}`,
    terminal: `subf in maple-font on variable
❯ git status --short --branch
## variable...origin/variable [先行 2 コミット]
M  src/components/ui/Dialog.tsx
A  src/components/ui/Dialog.focus.test.ts
M  src/hooks/use-theme.tsx
M  documentation/accessibility.md
?? notes/v8-checklist.md

❯ git diff --stat HEAD~1
 src/components/ui/Dialog.tsx       | 14 ++++++++---
 src/hooks/use-theme.tsx            |  9 +++++--
 documentation/accessibility.md     |  6 +++--
 3 files changed, 22 insertions(+), 7 deletions(-)  // 修正内容

❯ pnpm run typecheck && pnpm test
✓ tsrs --noEmit --fast (0 エラー · 0.61s)
✓ dialog.focus.test.ts (6 件 · 42ms)
✓ font-config.test.ts (8 件 · 19ms)
● テストファイル 2/2 成功 · 計 14 件成功 (0.38s)

❯ pnpm exec vite build --base=/maple-font/
dist/client/assets/index-D9kL2p.js      312.86 kB │ gzip: 98.41 kB
dist/client/assets/choose-B4mN8x.js      64.12 kB │ gzip: 18.74 kB
dist/client/assets/index-C7qR1v.css      42.08 kB │ gzip:  8.52 kB
✓ ビルド完了 1.24s · 19 ルート事前描画 (0.74s)

exit 0 · 合計 2.34s · 0 警告`,
  },
  kr: {
    agent: `› Escape 로 Dialog 를 닫으면 포커스가 <body> 로 이동합니다.
  초기 로드 시 다크 모드 화면 깜빡임도 함께 수정해 주세요.

• Explored
  └ Search onKeyDown.*Escape (3건 일치)
  └ Read src/components/ui/Dialog.tsx (38-64행)
  └ Read src/hooks/use-theme.tsx (1-42행)

• Edited src/components/ui/Dialog.tsx (+6 -2)
  42 - if (ev.key === "Escape" && open()) setOpen(false);
  42 + if (ev.key === "Escape" && open()) {
  43 +   ev.stopPropagation();
  44 +   setOpen(false);
  45 +   queueMicrotask(() => opener?.focus());
  46 + }

• Edited src/components/Document.tsx (+4 -0)
  18 + <script>{themeInitScript}</script>

• Ran pnpm run typecheck && pnpm test dialog.focus.test.ts
  └ ✓ 타입 검사 통과 (0 오류 · 0.62s)
  └ ✓ Escape 입력 시 트리거 포커스 복구 확인 (18ms)
  └ ✓ 14개 통과 · 0개 실패 (0.38s)

• 포커스 복구 수정 및 초기 테마 스크립트 인라인 완료.
─ 작업 시간 6s ─────────────────────────────────────`,
    agentPromptPlaceholder: '명령을 입력하거나 후속 질문…',
    agentStatusHint: 'gpt-6.3-astra max · 컨텍스트 84% 남음 · ? 단축키',
    markdown: `# Maple Mono v8 미리보기

\`코드\`·터미널·[노트](https://font.subf.dev)용 **둥근 고정폭 글꼴**.
*필기체 이탤릭*, 스마트 합자, 정확한 **2:1** 한영 정렬을 지원합니다.

> 팁: 실제 문서에서 \`!==\`, \`===\`, \`=>\`, \`->\` 합자를 확인하세요.
> 헷갈리는 기호도 선명합니다: \`@agent\`, \`$HOME\`, \`&\`, \`%\`, \`Q\`, \`0xA12\`.

## 릴리스 점검 목록
- \`100\`~\`800\` 가변 굵기 렌더링 확인
- Nerd Font 아이콘과 브랜치명 정렬 확인
- [x] \`zero\`, \`cv01\`, \`ss01\` 글리프 검증
- [ ] 배포 전 아카이브 용량 최종 점검

### 한글 고정폭 정렬 표
| 너비 | 단위 | 혼용 샘플            | 추천 용도   |
| ---- | ---- | -------------------- | ----------- |
| 표준 | 600u | 안녕하세요! 2:1 정렬 | 일상 코딩   |
| 좁게 | 550u | 분할 편집 및 비교    | 노트북 화면 |
| 슬림 | 500u | 터미널 로그와 표     | 넓은 로그   |

\`\`\`ts
export const ready = (lang: string) =>
  lang !== "" && lang.length >= 2 ? "부드러움 => 완료" : "재시도";
\`\`\`

---
1. 커스텀 빌드는 **Playground** 이용 · 2. 표준판은 ZIP 다운로드.`,
    code: `// 폰트 서브셋 로드 유틸 (@agent $HOME & % Q — 0xA12 / 8070)
export interface FetchOptions {
  retries?: number;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT = 8070;

export async function loadGlyphBundle(url: string, opts: FetchOptions = {}) {
  const limit = opts.retries ?? 3;
  const timeout = opts.timeoutMs ?? DEFAULT_TIMEOUT;

  for (let attempt = 1; attempt <= limit; attempt += 1) {
    if (url === "" || attempt > limit) break;
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(timeout) });
      if (res.status === 200 && res.headers.get("content-type") !== null) {
        const buf = await res.arrayBuffer();
        return { bytes: buf.byteLength, tag: "alpha => 준비됨", cached: false };
      }
    } catch {
      if (attempt === limit) throw new Error(\`\${limit}회 재시도 후 실패\`);
    }
  }
  return { bytes: 0, tag: "대체 글꼴 사용", cached: true };
}`,
    terminal: `subf in maple-font on variable
❯ git status --short --branch
## variable...origin/variable [앞섬 2개 커밋]
M  src/components/ui/Dialog.tsx
A  src/components/ui/Dialog.focus.test.ts
M  src/hooks/use-theme.tsx
M  documentation/accessibility.md
?? notes/v8-checklist.md

❯ git diff --stat HEAD~1
 src/components/ui/Dialog.tsx       | 14 ++++++++---
 src/hooks/use-theme.tsx            |  9 +++++--
 documentation/accessibility.md     |  6 +++--
 3 files changed, 22 insertions(+), 7 deletions(-)  // 포커스 수정

❯ pnpm run typecheck && pnpm test
✓ tsrs --noEmit --fast (0 오류 · 0.61s)
✓ dialog.focus.test.ts (6개 테스트 · 42ms)
✓ font-config.test.ts (8개 테스트 · 19ms)
● 테스트 파일 2/2 통과 · 총 14개 통과 (0.38s)

❯ pnpm exec vite build --base=/maple-font/
dist/client/assets/index-D9kL2p.js      312.86 kB │ gzip: 98.41 kB
dist/client/assets/choose-B4mN8x.js      64.12 kB │ gzip: 18.74 kB
dist/client/assets/index-C7qR1v.css      42.08 kB │ gzip:  8.52 kB
✓ 빌드 완료 1.24s · 19개 경로 사전 렌더링 (0.74s)

exit 0 · 총 2.34s · 0 경고`,
  },
}
