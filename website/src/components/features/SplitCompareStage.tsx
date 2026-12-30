import type { JSX } from '@solidjs/web'
import { Show, createSignal } from 'solid-js'

import { CodeHighlight } from '../CodeHighlight'

export interface SplitCompareStageProps {
  split: number
  onSplitChange: (next: number) => void
  code: string
  lang: 'code' | 'markdown'
  baseSizePx: number
  rightSizePx: number
  rightLabel: string
  mapleStyle: JSX.CSSProperties
  rightStyle: JSX.CSSProperties
  isRightLoading: boolean
  isRightFallback: boolean
  systemFontMissing: boolean
  fallbackLabel: string
  missingLabel: string
}

export function SplitCompareStage(props: SplitCompareStageProps): JSX.Element {
  const [dragging, setDragging] = createSignal(false)
  let stageRef: HTMLDivElement | undefined
  let dragPointerId: number | null = null
  let dragStartX = 0
  let dragStartY = 0
  let dragActivated = false

  const updateSplitFromClientX = (stage: HTMLElement, clientX: number) => {
    const rect = stage.getBoundingClientRect()
    if (rect.width <= 0) return
    const next = ((clientX - rect.left) / rect.width) * 100
    props.onSplitChange(Math.max(4, Math.min(96, next)))
  }

  const startDrag = (ev: PointerEvent, immediate: boolean) => {
    if (!stageRef) return
    dragPointerId = ev.pointerId
    dragStartX = ev.clientX
    dragStartY = ev.clientY
    dragActivated = immediate
    if (immediate) {
      setDragging(true)
      stageRef.setPointerCapture(ev.pointerId)
      updateSplitFromClientX(stageRef, ev.clientX)
    }
  }

  const onStagePointerDown = (ev: PointerEvent) => {
    // Allow vertical touch scrolling on the code area before locking onto a horizontal split drag.
    startDrag(ev, ev.pointerType === 'mouse')
  }

  const onHandlePointerDown = (ev: PointerEvent) => {
    ev.stopPropagation()
    startDrag(ev, true)
  }

  const onPointerMove = (ev: PointerEvent) => {
    if (!stageRef || dragPointerId !== ev.pointerId) return
    if (!dragActivated) {
      const dx = Math.abs(ev.clientX - dragStartX)
      const dy = Math.abs(ev.clientY - dragStartY)
      if (dx < 6 || dx <= dy) return
      dragActivated = true
      setDragging(true)
      stageRef.setPointerCapture(ev.pointerId)
    }
    updateSplitFromClientX(stageRef, ev.clientX)
  }

  const onPointerUp = (ev: PointerEvent) => {
    if (!stageRef || dragPointerId !== ev.pointerId) return
    if (stageRef.hasPointerCapture(ev.pointerId)) {
      stageRef.releasePointerCapture(ev.pointerId)
    }
    dragPointerId = null
    dragActivated = false
    setDragging(false)
  }

  const onKeyDown = (ev: KeyboardEvent) => {
    const step = ev.shiftKey ? 10 : 2
    if (ev.key === 'ArrowLeft') {
      ev.preventDefault()
      props.onSplitChange(Math.max(4, props.split - step))
    } else if (ev.key === 'ArrowRight') {
      ev.preventDefault()
      props.onSplitChange(Math.min(96, props.split + step))
    }
  }

  return (
    <div class="flex h-[420px] flex-col sm:h-[460px]">
      <div class="card-px flex h-10 shrink-0 items-center justify-between gap-3 border-b border-border bg-surface/70 font-mono text-xs">
        <span class="truncate font-semibold text-accent-ink">
          Maple Mono · {props.baseSizePx}px
        </span>
        <span class="inline-flex shrink-0 items-center gap-1.5 font-medium text-muted">
          <Show when={props.isRightLoading}>
            <span class="i-lucide-loader-circle block text-xs animate-spin text-accent-ink" />
          </Show>
          <span>{props.rightLabel} · {props.rightSizePx}px</span>
          <Show when={props.isRightFallback}>
            <span class="text-xs text-accent-ink">
              · {props.systemFontMissing ? props.missingLabel : props.fallbackLabel}
            </span>
          </Show>
        </span>
      </div>

      <div
        ref={stageRef}
        class="relative min-h-0 flex-1 cursor-ew-resize touch-pan-y overflow-hidden select-none"
        onPointerDown={onStagePointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <div class="card-px card-py absolute inset-0 overflow-hidden bg-surface-elevated/65">
          <div class={props.isRightLoading ? 'opacity-0' : 'opacity-100 transition-opacity'}>
            <CodeHighlight
              code={props.code}
              lang={props.lang}
              showLineNumbers
              class="leading-relaxed"
              style={props.rightStyle}
            />
          </div>
        </div>

        <div
          class="card-px card-py pointer-events-none absolute inset-0 overflow-hidden bg-surface"
          style={{ 'clip-path': `inset(0 ${100 - props.split}% 0 0)` }}
        >
          <CodeHighlight
            code={props.code}
            lang={props.lang}
            showLineNumbers
            class="leading-relaxed"
            style={props.mapleStyle}
          />
        </div>

        <div
          role="slider"
          tabindex={0}
          aria-label={`Compare Maple Mono and ${props.rightLabel}`}
          aria-valuemin={4}
          aria-valuemax={96}
          aria-valuenow={Math.round(props.split)}
          onKeyDown={onKeyDown}
          onPointerDown={onHandlePointerDown}
          class="group absolute inset-y-0 z-20 flex w-11 -translate-x-1/2 cursor-ew-resize touch-none items-center justify-center outline-none"
          style={{ left: `${props.split}%` }}
        >
          <span
            aria-hidden="true"
            class="pointer-events-none absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 bg-accent"
          />
          <div
            class={[
              'relative z-10 flex size-10 items-center justify-center rounded-full border border-accent bg-surface-elevated text-accent-ink shadow-pop transition-transform group-focus-visible:(ring-2 ring-accent) sm:size-9',
              { 'scale-105 ring-4 ring-accent-soft': dragging() },
            ]}
          >
            <span class="i-lucide-move-horizontal block text-base" />
          </div>
        </div>
      </div>
    </div>
  )
}
