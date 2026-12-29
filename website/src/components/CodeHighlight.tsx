import type { JSX } from '@solidjs/web'
import { For, createMemo } from 'solid-js'

type TokenKind =
  | 'plain'
  | 'comment'
  | 'string'
  | 'keyword'
  | 'type'
  | 'number'
  | 'func'
  | 'tag'
  | 'decorator'
  | 'attr'
  | 'operator'
  | 'punct'

interface Token {
  kind: TokenKind
  value: string
}

const KEYWORDS = new Set([
  'export',
  'import',
  'from',
  'const',
  'let',
  'var',
  'async',
  'await',
  'return',
  'if',
  'else',
  'class',
  'private',
  'public',
  'static',
  'void',
  'fn',
  'def',
  'func',
  'package',
  'struct',
  'impl',
  'match',
  'function',
  'new',
  'true',
  'false',
  'null',
  'nil',
  'None',
  'this',
  'auto',
  'template',
  'typename',
  'using',
  'namespace',
  'override',
  'record',
  'final',
  'and',
  'or',
  'not',
  'is',
  'main',
])

const TYPES = new Set([
  'string',
  'number',
  'boolean',
  'u16',
  'i32',
  'int',
  'float',
  'float64',
  'str',
  'bool',
  'double',
  'String',
  'List',
  'Map',
  'Vec',
  'Cell',
  'Test',
  'Debug',
  'JSX',
  'Agent',
  'Result',
  'T',
])

const TOKEN_COLORS: Record<TokenKind, string> = {
  plain: 'text-[var(--ink)]',
  comment: 'text-[var(--syn-comment)] italic',
  string: 'text-[var(--syn-string)]',
  keyword: 'text-[var(--syn-keyword)]',
  type: 'text-[var(--syn-type)]',
  number: 'text-[var(--syn-number)]',
  func: 'text-[var(--syn-func)]',
  tag: 'text-[var(--syn-accent)] font-medium',
  decorator: 'text-[var(--syn-accent)]',
  attr: 'text-[var(--syn-type)]',
  operator: 'text-[var(--syn-func)]',
  punct: 'text-[var(--syn-punct)]',
}

const TOKEN_RE =
  /(\/\/.*$|#(?![!{[(]).*$|`[^`]*`|"[^"]*"|'[^']*'|\[(?:TODO|TRACE|DEBUG|INFO|WARN|ERROR|FATAL|FIXME|NOTE|HACK|MARK|BUG|REVIEW)\]|<\/?[A-Za-z][\w-]*|\/?>|@[A-Za-z_]\w*|\b0x[0-9A-Fa-f]+\b|\b\d+(?:\.\d+)?\b|[A-Za-z_][\w-]*(?==)|[A-Za-z_]\w*(?=\s*\()|\b[A-Za-z_]\w*\b|===|!==|=>|->|>>=|->>|>=|<=|==|!=|:=|&&|\|\||[=!<>~|&+\-*/:;,.{}()[\]?]+|\s+)/g

function tokenizeLine(line: string): Token[] {
  const tokens: Token[] = []
  let match: RegExpExecArray | null
  TOKEN_RE.lastIndex = 0
  let lastIndex = 0
  let inTag = false

  while ((match = TOKEN_RE.exec(line)) !== null) {
    if (match.index > lastIndex) {
      tokens.push({ kind: 'plain', value: line.slice(lastIndex, match.index) })
    }
    const raw = match[0]
    let kind: TokenKind = 'plain'

    if (raw.startsWith('//') || (raw.startsWith('#') && !line.trimStart().startsWith('#include'))) {
      kind = 'comment'
    } else if (raw.startsWith('"') || raw.startsWith("'") || raw.startsWith('`')) {
      kind = 'string'
    } else if (raw.startsWith('[') && raw.endsWith(']')) {
      kind = 'tag'
    } else if (/^<\/?[A-Za-z]/.test(raw)) {
      kind = 'keyword'
      inTag = true
    } else if (raw === '>' || raw === '/>') {
      kind = 'punct'
      inTag = false
    } else if (raw.startsWith('@')) {
      kind = 'decorator'
    } else if (/^\d|^0x/.test(raw)) {
      kind = 'number'
    } else if (inTag && /^[A-Za-z_][\w-]*$/.test(raw)) {
      kind = 'attr'
    } else if (KEYWORDS.has(raw)) {
      kind = 'keyword'
    } else if (TYPES.has(raw)) {
      kind = 'type'
    } else if (/^[A-Za-z_]\w*$/.test(raw)) {
      const nextChar = line[match.index + raw.length]
      kind = nextChar === '(' ? 'func' : 'plain'
    } else if (/^(===|!==|=>|->|>>=|->>|>=|<=|==|!=|:=|&&|\|\|)$/.test(raw)) {
      kind = 'operator'
    } else if (/^[=!<>~|&+\-*/:;,.{}()[\]?]+$/.test(raw)) {
      kind = 'punct'
    }

    tokens.push({ kind, value: raw })
    lastIndex = match.index + raw.length
  }

  if (lastIndex < line.length) {
    tokens.push({ kind: 'plain', value: line.slice(lastIndex) })
  }
  return tokens
}

const MARKDOWN_HEADING_RE = /^(#{1,6})(\s+.*)$/
const MARKDOWN_RULE_RE = /^\|[\s:|-]+\|$/
const MARKDOWN_HR_RE = /^-{3,}$/
const MARKDOWN_FENCE_RE = /^(`{3,})(.*)$/

function tokenizeMarkdownLine(line: string): Token[] {
  const headingMatch = MARKDOWN_HEADING_RE.exec(line)
  if (headingMatch) {
    return [
      { kind: 'punct', value: headingMatch[1] ?? '' },
      { kind: 'keyword', value: headingMatch[2] ?? '' },
    ]
  }
  const fenceMatch = MARKDOWN_FENCE_RE.exec(line.trim())
  if (fenceMatch) {
    return [
      { kind: 'punct', value: fenceMatch[1] ?? '' },
      { kind: 'type', value: fenceMatch[2] ?? '' },
    ]
  }
  if (MARKDOWN_HR_RE.test(line.trim())) {
    return [{ kind: 'punct', value: line }]
  }
  if (MARKDOWN_RULE_RE.test(line.trim())) {
    return [{ kind: 'punct', value: line }]
  }
  if (line.trimStart().startsWith('>')) {
    const tokens: Token[] = []
    const re = /(`[^`]*`|\*\*[^*]+\*\*|->|=>|==|!=|\[[^\]]+\])/g
    let last = 0
    let m: RegExpExecArray | null
    while ((m = re.exec(line)) !== null) {
      if (m.index > last) {
        tokens.push({ kind: 'comment', value: line.slice(last, m.index) })
      }
      const val = m[0]
      if (val.startsWith('`')) {
        tokens.push({ kind: 'string', value: val })
      } else if (val.startsWith('**')) {
        tokens.push({ kind: 'type', value: val })
      } else {
        tokens.push({ kind: 'operator', value: val })
      }
      last = m.index + val.length
    }
    if (last < line.length) {
      tokens.push({ kind: 'comment', value: line.slice(last) })
    }
    return tokens
  }
  const tokens: Token[] = []
  const re =
    /(`[^`]*`|\[(?:TODO|TRACE|DEBUG|INFO|WARN|ERROR|FATAL|FIXME|NOTE|HACK|MARK|BUG|REVIEW)\]|\[x\]|\[ \]|\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*|@[A-Za-z_]\w*|\$[A-Z_]+|\|+|===|!==|>>=|->>|=>|->|-\|>)/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(line)) !== null) {
    if (m.index > last) {
      tokens.push({ kind: 'plain', value: line.slice(last, m.index) })
    }
    const val = m[0]
    if (val.startsWith('`')) {
      tokens.push({ kind: 'string', value: val })
    } else if (/^\[(?:TODO|TRACE|DEBUG|INFO|WARN|ERROR|FATAL|FIXME|NOTE|HACK|MARK|BUG|REVIEW)\]$/.test(val)) {
      tokens.push({ kind: 'tag', value: val })
    } else if (val === '[x]') {
      tokens.push({ kind: 'decorator', value: val })
    } else if (val === '[ ]') {
      tokens.push({ kind: 'punct', value: val })
    } else if (val.includes('](')) {
      tokens.push({ kind: 'func', value: val })
    } else if (val.startsWith('**')) {
      tokens.push({ kind: 'type', value: val })
    } else if (val.startsWith('@') || val.startsWith('$')) {
      tokens.push({ kind: 'decorator', value: val })
    } else if (/^\|+$/.test(val)) {
      tokens.push({ kind: 'punct', value: val })
    } else {
      tokens.push({ kind: 'operator', value: val })
    }
    last = m.index + val.length
  }
  if (last < line.length) {
    tokens.push({ kind: 'plain', value: line.slice(last) })
  }
  return tokens
}

interface CodeHighlightProps {
  code: string
  class?: string
  style?: JSX.CSSProperties
  showLineNumbers?: boolean
  lang?: 'code' | 'markdown'
}

export function CodeHighlight(props: CodeHighlightProps): JSX.Element {
  const lines = createMemo(() => props.code.split('\n'))

  return (
    <pre
      class={['maple-editor-code m-0 overflow-x-auto bg-transparent p-0 font-mono', props.class]}
      style={props.style}
    >
      <code style={props.style}>
        <For each={lines()} keyed={false}>
          {(line, idx) => {
            const tokens = createMemo(() =>
              props.lang === 'markdown' ? tokenizeMarkdownLine(line()) : tokenizeLine(line()),
            )
            return (
              <div class="flex min-h-[1.6em] whitespace-pre">
                {props.showLineNumbers && (
                  <span
                    aria-hidden="true"
                    class="mr-5 w-6 shrink-0 text-right text-[var(--subtle)] select-none"
                  >
                    {String(idx + 1).padStart(2, '0')}
                  </span>
                )}
                <span>
                  <For each={tokens()} keyed={false}>
                    {(tok) => <span class={TOKEN_COLORS[tok().kind]}>{tok().value}</span>}
                  </For>
                </span>
              </div>
            )
          }}
        </For>
      </code>
    </pre>
  )
}
