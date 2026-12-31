import { Select as BraceSelect } from 'brace-ui/select'
import type { JSX } from '@solidjs/web'
import { For, createEffect, createSignal } from 'solid-js'

export interface SelectOption<T extends string> {
  value: T
  label: string
  disabled?: boolean
  style?: JSX.CSSProperties
}

export interface SelectProps<T extends string> {
  label?: string
  labelClass?: string
  ariaLabel?: string
  placeholder?: string
  value: T
  options: readonly SelectOption<T>[]
  onChange: (value: T) => void
  align?: 'start' | 'end'
  size?: 'sm' | 'md'
  class?: string
  popupClass?: string
}

function handlePopupWheel(ev: WheelEvent): void {
  const popup = ev.currentTarget
  if (!(popup instanceof HTMLElement)) {
    return
  }
  const target = ev.target instanceof Element ? ev.target : null
  const list = target?.closest('[role="listbox"]')
  if (!(list instanceof HTMLElement) || !popup.contains(list)) {
    ev.preventDefault()
    return
  }
  if (list.scrollHeight <= list.clientHeight) {
    ev.preventDefault()
    return
  }
  const dy = ev.deltaY * (ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? list.clientHeight : 1)
  if (dy === 0 || ev.ctrlKey) {
    return
  }
  const maxScroll = list.scrollHeight - list.clientHeight
  if (dy > 0 && list.scrollTop + dy >= maxScroll) {
    list.scrollTop = maxScroll
    ev.preventDefault()
  } else if (dy < 0 && list.scrollTop + dy <= 0) {
    list.scrollTop = 0
    ev.preventDefault()
  }
}

export function Select<T extends string>(props: SelectProps<T>): JSX.Element {
  const [popupEl, setPopupEl] = createSignal<HTMLDivElement | null>(null)

  createEffect(
    () => popupEl(),
    (el) => {
      if (!el) return
      el.addEventListener('wheel', handlePopupWheel, { passive: false })
      return () => el.removeEventListener('wheel', handlePopupWheel)
    },
  )

  return (
    <div class={['space-y-1.5', props.class]}>
      {props.label && (
        <span class={['block font-mono text-xs font-medium uppercase tracking-wider text-subtle', props.labelClass]}>
          {props.label}
        </span>
      )}
      <BraceSelect.Root
        items={props.options}
        value={props.value}
        preventScroll
        onValueChange={(next) => {
          if (typeof next === 'string') {
            props.onChange(next as T)
          }
        }}
      >
        <BraceSelect.Trigger
          aria-label={props.ariaLabel ?? props.label ?? props.placeholder}
          class={[
            'flex w-full cursor-pointer items-center justify-between gap-2 rounded-sm border border-border-strong bg-surface-elevated px-3 font-mono text-xs text-ink shadow-control outline-none select-none transition-colors hover:(border-ink/30 bg-surface) focus-visible:(border-accent ring-2 ring-accent-soft)',
            props.size === 'sm' ? 'h-8' : 'h-9',
          ]}
        >
          <BraceSelect.Value
            placeholder={props.placeholder}
            class="truncate data-[placeholder]:text-subtle"
          />
          <BraceSelect.Icon class="shrink-0 text-muted transition-colors duration-150 data-[popup-open]:text-ink">
            <span class="i-lucide-chevrons-up-down block text-sm" />
          </BraceSelect.Icon>
        </BraceSelect.Trigger>
        <BraceSelect.Portal>
          <BraceSelect.Positioner
            side="bottom"
            align={props.align ?? 'start'}
            sideOffset={6}
            alignItemWithTrigger={false}
            class="z-[60] outline-none"
          >
            <BraceSelect.Popup
              ref={(el) => setPopupEl(el)}
              style={{ 'min-width': 'var(--anchor-width)' }}
              class={[
                'min-w-$anchor-width origin-top overscroll-contain data-[side=top]:origin-bottom rounded-md border border-border-strong bg-surface-elevated p-1 text-ink shadow-pop [transition-property:opacity,transform] duration-160 ease-out data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5',
                props.popupClass,
              ]}
            >
              <BraceSelect.List class="max-h-72 overflow-y-auto overscroll-contain outline-none">
                <For each={props.options}>
                  {(option) => (
                    <BraceSelect.Item
                      value={option.value}
                      disabled={option.disabled}
                      class="relative flex cursor-pointer items-center justify-between gap-3 rounded-sm px-2.5 py-1.5 font-mono text-xs text-muted outline-none select-none transition-colors data-[disabled]:(cursor-not-allowed opacity-40) data-[highlighted]:(bg-surface text-ink) data-[selected]:(font-medium text-ink)"
                    >
                      <BraceSelect.ItemText class="min-w-0 truncate" style={option.style}>
                        {option.label}
                      </BraceSelect.ItemText>
                      <span class="flex size-3.5 shrink-0 items-center justify-center">
                        <BraceSelect.ItemIndicator class="flex items-center justify-center text-accent-ink">
                          <span class="i-lucide-check block text-sm" />
                        </BraceSelect.ItemIndicator>
                      </span>
                    </BraceSelect.Item>
                  )}
                </For>
              </BraceSelect.List>
            </BraceSelect.Popup>
          </BraceSelect.Positioner>
        </BraceSelect.Portal>
      </BraceSelect.Root>
    </div>
  )
}
