import { Combobox as BraceCombobox } from 'brace-ui/combobox'
import type { JSX } from '@solidjs/web'
import { Show, createEffect, createSignal } from 'solid-js'

export interface ComboboxOption {
  value: string
  label: string
  style?: JSX.CSSProperties
}

export interface ComboboxProps<T extends ComboboxOption> {
  items: readonly T[]
  value: T
  onValueChange: (item: T) => void
  placeholder?: string
  ariaLabel?: string
  emptyText?: string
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

export function Combobox<T extends ComboboxOption>(props: ComboboxProps<T>): JSX.Element {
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
    <BraceCombobox.Root<T>
      items={props.items}
      value={props.value}
      preventScroll
      onValueChange={(next) => {
        if (next) {
          props.onValueChange(next)
        }
      }}
      itemToStringLabel={(item) => item.label}
      itemToStringValue={(item) => item.value}
      isItemEqualToValue={(a, b) => a.value === b.value}
    >
      <BraceCombobox.InputGroup
        class={[
          'relative flex min-w-0 items-center rounded-sm border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-3 transition-colors focus-within:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)])',
          props.size === 'sm' ? 'h-8' : 'h-9',
          props.class,
        ]}
      >
        <BraceCombobox.Input
          placeholder={props.placeholder}
          aria-label={props.ariaLabel ?? props.placeholder}
          class="w-full min-w-0 bg-transparent pr-2 font-mono text-[12px] text-[var(--ink)] outline-none placeholder:text-[var(--subtle)]"
        />
        <BraceCombobox.Trigger
          aria-label={props.ariaLabel ?? props.placeholder}
          class="flex shrink-0 cursor-pointer items-center text-[var(--muted)] transition-colors hover:text-[var(--ink)]"
        >
          <BraceCombobox.Icon class="transition-transform duration-150 data-[popup-open]:rotate-180">
            <span class="i-lucide-chevrons-up-down block size-3.5" />
          </BraceCombobox.Icon>
        </BraceCombobox.Trigger>
      </BraceCombobox.InputGroup>
      <BraceCombobox.Portal>
        <BraceCombobox.Positioner
          side="bottom"
          sideOffset={6}
          align={props.align ?? 'end'}
          class="z-50 outline-none"
        >
          <BraceCombobox.Popup
            ref={(el) => setPopupEl(el)}
            class={[
              'min-w-[var(--anchor-width)] origin-top overscroll-contain data-[side=top]:origin-bottom rounded-md border border-[var(--border-strong)] bg-[var(--surface-elevated)] p-1 text-[var(--ink)] shadow-[0_10px_28px_rgba(0,0,0,0.22)] [transition-property:opacity,transform] duration-160 ease-out data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5',
              props.popupClass,
            ]}
          >
            <Show when={props.emptyText}>
              <BraceCombobox.Empty class="px-3 py-2 font-mono text-[12px] text-[var(--subtle)] empty:hidden">
                {props.emptyText}
              </BraceCombobox.Empty>
            </Show>
            <BraceCombobox.List class="max-h-72 overflow-y-auto overscroll-contain outline-none">
              {(item: T) => (
                <BraceCombobox.Item
                  value={item}
                  class="flex cursor-pointer items-center justify-between gap-3 rounded-sm px-2.5 py-1.5 font-mono text-[12px] text-[var(--muted)] outline-none select-none data-[highlighted]:(bg-[var(--surface)] text-[var(--ink)]) data-[selected]:(font-medium text-[var(--ink)])"
                >
                  <span class="min-w-0 truncate" style={item.style}>
                    {item.label}
                  </span>
                  <span class="flex size-3.5 shrink-0 items-center justify-center">
                    <BraceCombobox.ItemIndicator class="flex items-center justify-center text-[var(--accent)]">
                      <span class="i-lucide-check block size-3.5" />
                    </BraceCombobox.ItemIndicator>
                  </span>
                </BraceCombobox.Item>
              )}
            </BraceCombobox.List>
          </BraceCombobox.Popup>
        </BraceCombobox.Positioner>
      </BraceCombobox.Portal>
    </BraceCombobox.Root>
  )
}
