#!/usr/bin/env node
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

import { NORMAL_PRESET_FEATURES } from '../src/data/features.ts'
import { CJK_ALIGNMENT_ROWS } from '../src/data/samples.ts'
import {
  type ArrowToken,
  HEADER_LIGATURES,
  HEADER_TAGS,
  INFINITE_ARROW_TOKENS,
  NERD_FONT_ICON_SAMPLES,
  NORMAL_PRESET_LINES,
  WIDTH_COMPARE_GRID,
  WIDTH_COMPARE_VARIANTS,
} from '../src/data/showcase.ts'

const __dirname = dirname(fileURLToPath(import.meta.url))
const repoRoot = resolve(__dirname, '..', '..')
const resourcesDir = resolve(repoRoot, 'resources')

interface ImageTarget {
  html: string
  out: string
  width: number
  height: number
  renderHtml: () => string
}

function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

function wrapDoc(style: string, body: string): string {
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <link rel="stylesheet" href="./shared.css" />
  <style>
${style}
  </style>
</head>
<body>
${body}
</body>
</html>
`
}

function toneClass(tone?: ArrowToken['tone']): string {
  if (tone === 'muted') return ' m'
  if (tone === 'accent') return ' a'
  if (tone === 'accent-alt') return ' s'
  return ''
}

function renderHeaderHtml(): string {
  const ligatures = HEADER_LIGATURES.map((tok) => {
    const cls = tok.tone === 'accent' ? ' class="hi"' : tok.tone === 'accent-alt' ? ' class="sg"' : ''
    return `      <span${cls}>${escapeHtml(tok.text)}</span>`
  }).join('\n')

  const tags = HEADER_TAGS.map((tag) => `      <span>${escapeHtml(tag)}</span>`).join(
    '\n      <span class="sep">·</span>\n',
  )

  return wrapDoc(
    `    .canvas {
      padding: 86px 96px 76px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }

    .query-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 48px;
      margin-top: 26px;
    }

    .sql {
      flex: 0 0 auto;
      font-size: 38px;
      font-weight: 500;
      line-height: 1.56;
      letter-spacing: -0.015em;
      white-space: pre;
    }

    .kw { color: var(--ink); font-weight: 600; }
    .type { color: var(--syn-type); }
    .fn { color: var(--syn-func); }
    .tag { color: var(--syn-keyword); }
    .eq { color: var(--syn-punct); }
    .str { color: var(--syn-string); }
    .pt { color: var(--subtle); }

    .result-box {
      position: relative;
      flex: 1 1 auto;
      min-width: 0;
      border: 2px solid var(--border-strong);
      border-radius: 16px;
      background: rgba(29, 27, 24, 0.72);
      padding: 46px 36px 40px;
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 10px 30px rgba(0, 0, 0, 0.24);
    }

    .result-label {
      position: absolute;
      top: -16px;
      left: 24px;
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 3px 14px;
      border-radius: 9999px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      font-size: 17px;
      font-weight: 600;
      letter-spacing: 0.12em;
      color: var(--muted);
    }

    .result-text {
      font-size: 31px;
      font-style: italic;
      font-weight: 600;
      line-height: 1.3;
      letter-spacing: -0.01em;
      color: var(--ink);
      white-space: nowrap;
    }

    .agent {
      color: var(--accent);
      font-weight: 750;
      text-decoration: underline;
      text-decoration-color: var(--accent-line);
      text-decoration-thickness: 2.5px;
      text-underline-offset: 6px;
    }

    .ligatures {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 28px 4px;
      border-top: 1px solid var(--border);
      border-bottom: 1px solid var(--border);
      font-size: 32px;
      color: var(--subtle);
    }

    .ligatures .hi { color: var(--accent); }
    .ligatures .sg { color: var(--accent-alt); }

    .features {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 24px;
      font-size: 26px;
      font-weight: 450;
      letter-spacing: 0.01em;
      color: var(--muted);
    }

    .sep { color: #524b42; }`,
    `  <div class="canvas">
    <div class="frame"></div>

    <div class="query-row">
      <div class="sql"><span class="kw">SELECT</span> <span class="type">maple-font</span>
<span class="kw">FROM</span> <span class="fn">subframe7536</span>
<span class="kw">WHERE</span> <span class="tag">tag</span> <span class="eq">=</span> <span class="str">"V8"</span><span class="pt">;</span></div>

      <div class="result-box">
        <span class="result-label">
          <span class="dot"></span>
          <span>RESULT</span>
        </span>
        <span class="result-text">Smooth your <span class="agent">agent</span> flow</span>
      </div>
    </div>

    <div class="ligatures">
${ligatures}
    </div>

    <div class="features">
${tags}
    </div>
  </div>`,
  )
}

function renderCjkHtml(): string {
  const rows = CJK_ALIGNMENT_ROWS.map((row) => {
    const cls = row.code === 'EN' ? 'row' : `row row-${row.code.toLowerCase()}`
    return `      <div class="${cls}">
        <span class="code">${escapeHtml(row.code)}</span>
        <span class="cjk-ruler">${escapeHtml(row.cells.join(''))}</span>
      </div>`
  }).join('\n')

  return wrapDoc(
    `    .canvas {
      padding: 64px 72px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 28px;
    }

    .head {
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .eyebrow {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-size: 16px;
      font-weight: 500;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--muted);
    }

    .eyebrow .dot { background: var(--accent-alt); }
    .ratio { font-size: 16px; color: var(--subtle); }

    .card {
      padding: 36px 44px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }

    .row {
      display: flex;
      align-items: center;
      gap: 28px;
    }

    .code {
      width: 52px;
      flex: 0 0 52px;
      font-size: 17px;
      font-weight: 600;
      letter-spacing: 0.08em;
      color: var(--subtle);
    }

    .cjk-ruler {
      font-size: 28px;
      line-height: 1.28;
      color: var(--ink);
    }

    .row-cn .cjk-ruler { font-family: 'Maple Mono VF', 'Maple Mono CJK CN', monospace; }
    .row-tc .cjk-ruler { font-family: 'Maple Mono VF', 'Maple Mono CJK TC', monospace; }
    .row-jp .cjk-ruler { font-family: 'Maple Mono VF', 'Maple Mono CJK JP', monospace; }
    .row-kr .cjk-ruler { font-family: 'Maple Mono VF', 'Maple Mono CJK KR', monospace; }
    .row-sym .cjk-ruler { color: var(--muted); }`,
    `  <div class="canvas">
    <div class="frame"></div>

    <div class="head">
      <div class="eyebrow"><span class="dot"></span><span>2:1 CJK Alignment</span></div>
      <div class="ratio">Latin 600u · CJK 1200u</div>
    </div>

    <div class="card">
${rows}
    </div>
  </div>`,
  )
}

function renderArrowsHtml(): string {
  const tokens = INFINITE_ARROW_TOKENS.map(
    (arrow) => `        <span class="tok${toneClass(arrow.tone)}">${escapeHtml(arrow.text)}</span>`,
  ).join('\n')

  return wrapDoc(
    `    .canvas {
      padding: 64px 60px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 28px;
    }

    .head {
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .eyebrow {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-size: 16px;
      font-weight: 500;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--muted);
    }

    .eyebrow .dot { background: var(--accent-alt); }
    .hint { font-size: 16px; color: var(--subtle); }

    .card {
      padding: 40px 44px;
      font-feature-settings: 'calt' 1, 'ss08' 1;
      font-variant-ligatures: contextual;
    }

    .grid {
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 24px 20px;
      font-size: 25.6px;
      line-height: 1.35;
    }

    .tok { white-space: nowrap; color: var(--ink); }
    .m { color: var(--muted); }
    .a { color: var(--accent); }
    .s { color: var(--accent-alt); }`,
    `  <div class="canvas">
    <div class="frame"></div>

    <div class="head">
      <div class="eyebrow"><span class="dot"></span><span>Infinite Arrow Ligatures</span></div>
      <div class="hint">calt + ss08</div>
    </div>

    <div class="card">
      <div class="grid">
${tokens}
      </div>
    </div>
  </div>`,
  )
}

function renderNormalLines(diffClass: 'd' | 'n'): string {
  return NORMAL_PRESET_LINES.map((line) =>
    line
      .map((seg) => {
        const classes: string[] = []
        if (seg.italic) classes.push('it')
        if (seg.changed) classes.push(diffClass)
        const text = escapeHtml(seg.text)
        return classes.length > 0 ? `<span class="${classes.join(' ')}">${text}</span>` : text
      })
      .join(''),
  ).join('\n')
}

function renderNormalHtml(): string {
  const normalSettings = ["'calt' 1", ...NORMAL_PRESET_FEATURES.map((id) => `'${id}' 1`)].join(
    ', ',
  )

  return wrapDoc(
    `    .canvas {
      padding: 60px 76px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 24px;
    }

    .card { padding: 28px 44px 32px; }

    .card-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 16px;
      margin-bottom: 18px;
      border-bottom: 1px solid var(--border);
    }

    .card-title { font-size: 23px; font-weight: 700; color: var(--ink); }

    pre {
      font-size: 23px;
      line-height: 1.65;
      color: var(--muted);
      white-space: pre;
      font-feature-settings: 'calt' 1;
    }

    .normal pre {
      font-feature-settings: ${normalSettings};
    }

    .it { font-style: italic; }

    .d {
      border-radius: 4px;
      background: var(--diff-default-bg);
      color: var(--diff-default-ink);
    }

    .n {
      border-radius: 4px;
      background: var(--diff-normal-bg);
      color: var(--diff-normal-ink);
    }`,
    `  <div class="canvas">
    <div class="frame"></div>

    <div class="card">
      <div class="card-head">
        <span class="card-title">Default</span>
        <span class="badge badge-default">Default</span>
      </div>
      <pre>${renderNormalLines('d')}</pre>
    </div>

    <div class="card normal">
      <div class="card-head">
        <span class="card-title">Normal</span>
        <span class="badge badge-normal">Normal Preset</span>
      </div>
      <pre>${renderNormalLines('n')}</pre>
    </div>
  </div>`,
  )
}

function renderWidthsHtml(): string {
  const rows = WIDTH_COMPARE_VARIANTS.map(
    (item) => `      <div class="row ${item.id}">
        <div class="label">
          <span class="name">${escapeHtml(item.label)}</span>
          <span class="units">${item.units} u · ${escapeHtml(item.subtitle)}</span>
        </div>
        <div class="sample-wrap">
          <div class="sample">${escapeHtml(WIDTH_COMPARE_GRID)}</div>
        </div>
      </div>`,
  ).join('\n\n')

  return wrapDoc(
    `    .canvas {
      padding: 64px 76px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 28px;
    }

    .card {
      padding: 34px 48px;
      display: flex;
      flex-direction: column;
      gap: 28px;
    }

    .row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 40px;
    }

    .label {
      width: 220px;
      flex: 0 0 220px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .name {
      font-size: 32px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }

    .units { font-size: 18px; color: var(--muted); }
    .sample-wrap { flex: 1 1 auto; display: flex; align-items: center; }

    .sample {
      display: inline-block;
      font-size: 34px;
      line-height: 1.38;
      white-space: pre;
      font-feature-settings: 'calt' 0;
      font-variant-ligatures: none;
      color: var(--ink);
      border-left: 2px dashed var(--line-color);
      border-right: 2px dashed var(--line-color);
      background-image: repeating-linear-gradient(
        to right,
        transparent 0ch,
        transparent 1ch,
        rgba(236, 232, 223, 0.055) 1ch,
        rgba(236, 232, 223, 0.055) 2ch
      );
      padding: 6px 0;
    }

    .default { --line-color: rgba(143, 166, 142, 0.75); }
    .default .name { color: var(--accent-alt); }
    .default .sample { font-family: 'Maple Mono VF', monospace; }

    .narrow { --line-color: rgba(130, 178, 217, 0.75); }
    .narrow .name { color: var(--syn-func); }
    .narrow .sample { font-family: 'Maple Mono NR VF', monospace; }

    .slim { --line-color: rgba(229, 192, 123, 0.75); }
    .slim .name { color: var(--syn-type); }
    .slim .sample { font-family: 'Maple Mono SL VF', monospace; }

    .row + .row {
      padding-top: 30px;
      border-top: 1px solid var(--border);
    }`,
    `  <div class="canvas">
    <div class="frame"></div>

    <div class="card">
${rows}
    </div>
  </div>`,
  )
}

function renderNerdFontsHtml(): string {
  const variants = [
    {
      id: 'default',
      label: 'NF (Default)',
      desc: '600u width · original large icon size',
      barPct: (inkWidth: number) => `${(inkWidth / 10).toFixed(1)}%`,
      units: () => 600,
    },
    {
      id: 'mono',
      label: 'NF Mono',
      desc: 'Scaled strictly inside a single 600u cell',
      barPct: () => '60%',
      units: () => 600,
    },
    {
      id: 'propo',
      label: 'NF Propo',
      desc: 'Proportional widths (750u–961u) for UI labels',
      barPct: (inkWidth: number) => `${(inkWidth / 10).toFixed(1)}%`,
      units: (inkWidth: number) => inkWidth,
    },
  ]

  const sections = variants
    .map((variant) => {
      const figures = NERD_FONT_ICON_SAMPLES.map((item) => {
        const entity = `&#x${item.glyph.codePointAt(0)!.toString(16)};`
        return `          <figure class="item"><div class="stage"><div class="advance"><span class="glyph">${entity}</span></div></div><div class="meter"><div class="bar" style="width:${variant.barPct(item.inkWidth)}"></div></div><figcaption class="meta"><span class="label">${escapeHtml(item.name)}</span><span class="width">${variant.units(item.inkWidth)} <span>u</span></span></figcaption></figure>`
      }).join('\n')

      return `      <section class="variant ${variant.id}">
        <div class="variant-head">
          <h2 class="variant-title">${escapeHtml(variant.label)}</h2>
          <p class="variant-desc">${escapeHtml(variant.desc)}</p>
        </div>
        <div class="icons-grid">
${figures}
        </div>
      </section>`
    })
    .join('\n\n')

  return wrapDoc(
    `    .canvas {
      padding: 58px 72px;
      display: flex;
      flex-direction: column;
      justify-content: center;
    }

    .card { overflow: hidden; }

    .variant {
      padding: 28px 44px;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }

    .variant + .variant { border-top: 1px solid var(--border); }

    .variant-head {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 24px;
    }

    .variant-title {
      font-size: 26px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }

    .variant-desc { font-size: 15px; color: var(--muted); }

    .icons-grid {
      --nf-px: 72px;
      display: grid;
      grid-template-columns: repeat(6, minmax(0, 1fr));
      gap: 20px;
    }

    .item { display: flex; flex-direction: column; gap: 10px; }

    .stage {
      position: relative;
      height: calc(var(--nf-px) + 18px);
      display: flex;
      align-items: flex-end;
      border-bottom: 1px solid var(--border-strong);
    }

    .advance {
      position: absolute;
      bottom: 0;
      left: 0;
      height: calc(var(--nf-px) + 10px);
      display: flex;
      align-items: flex-end;
      border-left: 1px dashed var(--line-color);
      border-right: 1px dashed var(--line-color);
    }

    .glyph {
      font-size: var(--nf-px);
      line-height: 1;
      color: var(--ink);
      font-feature-settings: normal;
      font-variation-settings: normal;
    }

    .meter {
      position: relative;
      width: var(--nf-px);
      height: 6px;
      border-top: 1px solid var(--border-strong);
    }

    .bar {
      height: 4px;
      margin-top: -2px;
      border-radius: 9999px;
      background: var(--bar-color);
    }

    .meta { display: flex; flex-direction: column; gap: 2px; }
    .label { font-size: 13.5px; color: var(--subtle); }
    .width { font-size: 14px; color: var(--ink); }
    .width span { color: var(--muted); }

    .default { --line-color: rgba(157, 194, 140, 0.78); --bar-color: var(--syn-string); }
    .default .variant-title { color: var(--syn-string); }
    .default .glyph { font-family: 'Maple Preview NF'; }

    .mono { --line-color: rgba(130, 178, 217, 0.72); --bar-color: var(--syn-func); }
    .mono .variant-title { color: var(--syn-func); }
    .mono .glyph { font-family: 'Maple Preview NF Mono'; }

    .propo { --line-color: rgba(229, 192, 123, 0.72); --bar-color: var(--syn-type); }
    .propo .variant-title { color: var(--syn-type); }
    .propo .glyph { font-family: 'Maple Preview NF Propo'; }`,
    `  <div class="canvas">
    <div class="frame"></div>

    <div class="card">
${sections}
    </div>
  </div>`,
  )
}

const TARGETS: readonly ImageTarget[] = [
  { html: 'header.html', out: 'header.png', width: 1200, height: 630, renderHtml: renderHeaderHtml },
  { html: '2-1.html', out: '2-1.webp', width: 1200, height: 540, renderHtml: renderCjkHtml },
  {
    html: 'preview-infinite-arrows.html',
    out: 'preview-infinite-arrows.webp',
    width: 1200,
    height: 590,
    renderHtml: renderArrowsHtml,
  },
  {
    html: 'preview-normal.html',
    out: 'preview-normal.webp',
    width: 1200,
    height: 960,
    renderHtml: renderNormalHtml,
  },
  {
    html: 'preview-widths.html',
    out: 'preview-widths.webp',
    width: 1200,
    height: 880,
    renderHtml: renderWidthsHtml,
  },
  {
    html: 'preview-nerd-fonts.html',
    out: 'preview-nerd-fonts.webp',
    width: 1200,
    height: 960,
    renderHtml: renderNerdFontsHtml,
  },
]

function findChrome(): string {
  const candidates = [
    process.env.CHROME_PATH,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ].filter((bin): bin is string => Boolean(bin))

  for (const bin of candidates) {
    if (existsSync(bin)) {
      return bin
    }
  }
  throw new Error('No Chrome/Chromium binary found. Set CHROME_PATH and retry.')
}

function run(command: string, args: string[]): void {
  const result = spawnSync(command, args, { stdio: 'inherit' })
  if (result.error) {
    throw result.error
  }
  if (result.status !== 0) {
    process.exit(result.status ?? 1)
  }
}

function hasCommand(command: string): boolean {
  const result = spawnSync(command, ['-version'], { stdio: 'ignore' })
  return !result.error && result.status === 0
}

function convertToWebp(pngPath: string, webpPath: string): void {
  if (hasCommand('cwebp')) {
    run('cwebp', ['-quiet', '-q', '90', '-m', '6', pngPath, '-o', webpPath])
    return
  }
  if (hasCommand('ffmpeg')) {
    run('ffmpeg', ['-loglevel', 'error', '-y', '-i', pngPath, '-quality', '90', webpPath])
    return
  }
  run('uv', [
    'run',
    'python',
    '-c',
    'import sys; from PIL import Image; Image.open(sys.argv[1]).save(sys.argv[2], "WEBP", quality=90, method=6)',
    pngPath,
    webpPath,
  ])
}

const chrome = findChrome()
const tempDir = mkdtempSync(resolve(tmpdir(), 'maple-image-gen-'))
const filter = new Set(process.argv.slice(2))

try {
  for (const target of TARGETS) {
    if (filter.size > 0 && !filter.has(target.out) && !filter.has(target.html)) {
      continue
    }
    const htmlPath = resolve(__dirname, 'image-gen', target.html)
    writeFileSync(htmlPath, target.renderHtml(), 'utf-8')

    const htmlUrl = pathToFileURL(htmlPath).href
    const outPath = resolve(resourcesDir, target.out)
    const isWebp = target.out.endsWith('.webp')
    const pngPath = isWebp ? resolve(tempDir, `${target.out}.png`) : outPath

    console.log(`[image-gen] Rendering ${target.out} (${target.width}x${target.height})...`)
    run(chrome, [
      '--headless=new',
      '--disable-gpu',
      '--hide-scrollbars',
      '--allow-file-access-from-files',
      '--virtual-time-budget=3000',
      `--window-size=${target.width},${target.height}`,
      `--screenshot=${pngPath}`,
      htmlUrl,
    ])

    if (isWebp) {
      convertToWebp(pngPath, outPath)
    }
  }
} finally {
  rmSync(tempDir, { recursive: true, force: true })
}
