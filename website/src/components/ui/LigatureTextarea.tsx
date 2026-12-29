import type { JSX } from '@solidjs/web'
import { For, Show, createEffect, createMemo, createSignal } from 'solid-js'

export interface LigatureTextareaProps {
  value: string
  onInput: (value: string) => void
  ariaLabel: string
  style?: JSX.CSSProperties
  /** Classes applied to the outer wrapper (sizing, flex, positioning). */
  containerClass?: string
  /** Shared typography & padding classes applied to the textarea (and synced to the mirror). */
  class?: string
  /** `'scroll'` for fixed-height scrollable editors; `'auto'` for CSS-grid auto-growing fields. */
  mode?: 'scroll' | 'auto'
  rows?: number
  wrap?: 'soft' | 'hard' | 'off'
  spellcheck?: boolean
  placeholder?: string
}

const CJK_SCRIPT_RE = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u
const STATUS_TAG_TOKEN_RE = /(\[[A-Za-z]{3,6}\]|\([A-Za-z]{3,6}\))/g

interface MirrorSegment {
  text: string
  isolateTag: boolean
}

function splitMirrorSegments(text: string): MirrorSegment[] {
  const lines = text.split('\n')
  const segments: MirrorSegment[] = []
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? ''
    if (CJK_SCRIPT_RE.test(line)) {
      STATUS_TAG_TOKEN_RE.lastIndex = 0
      let last = 0
      let match: RegExpExecArray | null
      while ((match = STATUS_TAG_TOKEN_RE.exec(line)) !== null) {
        if (match.index > last) {
          segments.push({ text: line.slice(last, match.index), isolateTag: false })
        }
        segments.push({ text: match[0], isolateTag: true })
        last = match.index + match[0].length
      }
      if (last < line.length) {
        segments.push({ text: line.slice(last), isolateTag: false })
      }
    } else {
      segments.push({ text: line, isolateTag: false })
    }
    if (i < lines.length - 1) {
      segments.push({ text: '\n', isolateTag: false })
    }
  }
  return segments
}

function mirrorDisplayText(value: string): string {
  if (!value) {
    return '\u200b'
  }
  return value.endsWith('\n') ? `${value}\u200b` : value
}

/**
 * Editable textarea backed by a read-only `<pre>` mirror layer.
 *
 * Rendering contextual OpenType ligatures inside a `<pre>` while keeping the
 * `<textarea>` transparent avoids Chromium/WebKit bugs where ligature runs drop
 * glyphs during editing.
 */
export function LigatureTextarea(props: LigatureTextareaProps): JSX.Element {
  const mode = createMemo(() => props.mode ?? 'scroll')
  const [textareaEl, setTextareaEl] = createSignal<HTMLTextAreaElement | undefined>()
  const [mirrorEl, setMirrorEl] = createSignal<HTMLPreElement | undefined>()

  const [composition, setComposition] = createSignal<{ start: number; end: number } | null>(null)

  const syncMirror = (textarea: HTMLTextAreaElement, mirror: HTMLPreElement) => {
    const computed = window.getComputedStyle(textarea)
    const padTop = (Number.parseFloat(computed.paddingTop) || 0) + (Number.parseFloat(computed.borderTopWidth) || 0)
    const padRight =
      (Number.parseFloat(computed.paddingRight) || 0) + (Number.parseFloat(computed.borderRightWidth) || 0)
    const padBottom =
      (Number.parseFloat(computed.paddingBottom) || 0) + (Number.parseFloat(computed.borderBottomWidth) || 0)
    const padLeft =
      (Number.parseFloat(computed.paddingLeft) || 0) + (Number.parseFloat(computed.borderLeftWidth) || 0)
    const fontSize = Number.parseFloat(computed.fontSize) || 16
    const lineHeight = Number.parseFloat(computed.lineHeight) || fontSize * 1.4

    mirror.style.padding = `${padTop}px ${padRight}px ${padBottom}px ${padLeft}px`
    mirror.style.width = `${Math.max(0, textarea.clientWidth)}px`
    // Keep the mirror taller than the viewport so scrolling to the end never clips the last line.
    mirror.style.height = `${Math.max(textarea.clientHeight, textarea.scrollHeight + lineHeight)}px`
    mirror.style.transform = `translate3d(${-textarea.scrollLeft}px, ${-textarea.scrollTop}px, 0)`
    mirror.style.overflowWrap = textarea.wrap === 'off' ? 'normal' : 'break-word'
  }

  createEffect(
    () =>
      ({
        currentMode: mode(),
        textarea: textareaEl(),
        mirror: mirrorEl(),
        value: props.value,
        style: props.style,
      }) as const,
    ({ currentMode, textarea, mirror }) => {
      if (typeof window === 'undefined' || currentMode !== 'scroll' || !textarea || !mirror) {
        return
      }
      const raf = window.requestAnimationFrame(() => syncMirror(textarea, mirror))
      return () => window.cancelAnimationFrame(raf)
    },
  )

  createEffect(
    () => ({ currentMode: mode(), textarea: textareaEl(), mirror: mirrorEl() }),
    ({ currentMode, textarea, mirror }) => {
      if (typeof window === 'undefined' || currentMode !== 'scroll' || !textarea || !mirror) {
        return
      }
      syncMirror(textarea, mirror)
      const observer = new ResizeObserver(() => syncMirror(textarea, mirror))
      observer.observe(textarea)
      const onScroll = () => syncMirror(textarea, mirror)
      textarea.addEventListener('scroll', onScroll, { passive: true })
      return () => {
        observer.disconnect()
        textarea.removeEventListener('scroll', onScroll)
      }
    },
  )

  const compositionParts = createMemo(() => {
    const range = composition()
    if (!range || range.end <= range.start) {
      return null
    }
    const text = props.value
    const end = Math.min(text.length, range.end)
    const start = Math.min(end, Math.max(0, range.start))
    if (end <= start) {
      return null
    }
    const after = text.slice(end)
    return {
      before: text.slice(0, start),
      active: text.slice(start, end),
      after: after.endsWith('\n') ? `${after}\u200b` : after,
    }
  })

  const updateComposition = (textarea: HTMLTextAreaElement) => {
    setComposition({
      start: textarea.selectionStart ?? 0,
      end: textarea.selectionEnd ?? 0,
    })
  }

  const renderSegments = (text: string) => (
    <For each={splitMirrorSegments(text)} keyed={false}>
      {(part) => (
        <Show when={part().isolateTag} fallback={part().text}>
          <span class="inline-block">{part().text}</span>
        </Show>
      )}
    </For>
  )

  const mirrorContent = () => (
    <Show
      when={!props.value && props.placeholder}
      fallback={
        <Show
          when={compositionParts()}
          fallback={renderSegments(mirrorDisplayText(props.value))}
        >
          {(parts) => (
            <>
              {renderSegments(parts().before)}
              <span class="underline decoration-[var(--accent)] decoration-dotted underline-offset-4">
                {parts().active}
              </span>
              {renderSegments(parts().after)}
            </>
          )}
        </Show>
      }
    >
      <span class="text-[var(--subtle)]">{props.placeholder}</span>
    </Show>
  )

  return (
    <Show
      when={mode() === 'scroll'}
      fallback={
        <div class={['grid grid-cols-[minmax(0,1fr)]', props.containerClass]}>
          <pre
            ref={setMirrorEl}
            aria-hidden="true"
            class={[
              'maple-editor-code pointer-events-none col-start-1 row-start-1 m-0 min-h-[1.45em] min-w-0 whitespace-pre-wrap break-words bg-transparent font-mono text-[var(--ink)]',
              props.class,
            ]}
            style={props.style}
          >
            {mirrorContent()}
          </pre>
          <textarea
            ref={setTextareaEl}
            rows={props.rows ?? 1}
            wrap={props.wrap ?? 'soft'}
            value={props.value}
            onInput={(e) => {
              props.onInput(e.currentTarget.value)
              if (e.isComposing) {
                updateComposition(e.currentTarget)
              }
            }}
            onCompositionStart={(e) => updateComposition(e.currentTarget)}
            onCompositionUpdate={(e) => updateComposition(e.currentTarget)}
            onCompositionEnd={() => setComposition(null)}
            spellcheck={props.spellcheck ?? false}
            aria-label={props.ariaLabel}
            class={[
              'maple-editor-code maple-ligature-overlay col-start-1 row-start-1 m-0 block h-full min-w-0 w-full resize-none overflow-hidden whitespace-pre-wrap break-words border-0 p-0 font-mono outline-none',
              props.class,
            ]}
            style={props.style}
          />
        </div>
      }
    >
      <div class={['relative overflow-hidden', props.containerClass]}>
        <pre
          ref={setMirrorEl}
          aria-hidden="true"
          class={[
            'maple-editor-code pointer-events-none absolute top-0 left-0 m-0 overflow-visible whitespace-pre-wrap break-words bg-transparent font-mono text-[var(--ink)]',
            props.class,
          ]}
          style={props.style}
        >
          {mirrorContent()}
        </pre>
        <textarea
          ref={setTextareaEl}
          wrap={props.wrap ?? 'soft'}
          value={props.value}
          onInput={(e) => {
            props.onInput(e.currentTarget.value)
            if (e.isComposing) {
              updateComposition(e.currentTarget)
            }
            const mirror = mirrorEl()
            if (mirror && mode() === 'scroll') {
              syncMirror(e.currentTarget, mirror)
            }
          }}
          onCompositionStart={(e) => updateComposition(e.currentTarget)}
          onCompositionUpdate={(e) => updateComposition(e.currentTarget)}
          onCompositionEnd={(e) => {
            setComposition(null)
            const mirror = mirrorEl()
            if (mirror && mode() === 'scroll') {
              syncMirror(e.currentTarget, mirror)
            }
          }}
          spellcheck={props.spellcheck ?? false}
          aria-label={props.ariaLabel}
          class={[
            'maple-editor-code maple-ligature-overlay absolute inset-0 z-10 m-0 block h-full w-full resize-none overflow-y-auto whitespace-pre-wrap break-words border-0 font-mono outline-none',
            props.class,
          ]}
          style={props.style}
        />
      </div>
    </Show>
  )
}
