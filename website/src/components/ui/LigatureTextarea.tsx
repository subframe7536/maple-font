import type { JSX } from '@solidjs/web'
import { Show, createEffect, createMemo, createSignal } from 'solid-js'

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

  const syncMirror = () => {
    const textarea = textareaEl()
    const mirror = mirrorEl()
    if (!textarea || !mirror || mode() !== 'scroll') {
      return
    }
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
    () => [mode(), props.value, props.style] as const,
    ([currentMode]) => {
      if (typeof window === 'undefined' || currentMode !== 'scroll') {
        return
      }
      const raf = window.requestAnimationFrame(syncMirror)
      return () => window.cancelAnimationFrame(raf)
    },
  )

  createEffect(
    () => ({ currentMode: mode(), textarea: textareaEl() }),
    ({ currentMode, textarea }) => {
      if (typeof window === 'undefined' || currentMode !== 'scroll' || !textarea) {
        return
      }
      syncMirror()
      const observer = new ResizeObserver(syncMirror)
      observer.observe(textarea)
      const onScroll = () => syncMirror()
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

  const mirrorContent = () => (
    <Show when={compositionParts()} fallback={mirrorDisplayText(props.value)}>
      {(parts) => (
        <>
          {parts().before}
          <span class="underline decoration-[var(--accent)] decoration-dotted underline-offset-4">
            {parts().active}
          </span>
          {parts().after}
        </>
      )}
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
            syncMirror()
          }}
          onCompositionStart={(e) => updateComposition(e.currentTarget)}
          onCompositionUpdate={(e) => updateComposition(e.currentTarget)}
          onCompositionEnd={() => {
            setComposition(null)
            syncMirror()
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
