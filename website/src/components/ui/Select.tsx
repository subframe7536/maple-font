import { Select as BraceSelect } from 'brace-ui/select'
import type { JSX } from '@solidjs/web'
import { For } from 'solid-js'

export interface SelectOption<T extends string> {
  value: T
  label: string
  disabled?: boolean
}

export interface SelectProps<T extends string> {
  label?: string
  value: T
  options: readonly SelectOption<T>[]
  onChange: (value: T) => void
  class?: string
}

export function Select<T extends string>(props: SelectProps<T>): JSX.Element {
  return (
    <div class={`space-y-1.5 ${props.class ?? ''}`}>
      {props.label && (
        <span class="block font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--subtle)]">
          {props.label}
        </span>
      )}
      <BraceSelect.Root
        items={props.options}
        value={props.value}
        onValueChange={(next) => {
          if (typeof next === 'string') {
            props.onChange(next as T)
          }
        }}
      >
        <BraceSelect.Trigger
          aria-label={props.label}
          class="flex h-9 w-full cursor-pointer items-center justify-between gap-2 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-elevated)] px-3 font-mono text-[12.5px] text-[var(--ink)] shadow-[0_1px_2px_rgba(0,0,0,0.06)] outline-none select-none transition-colors hover:(border-[var(--ink)]/30 bg-[var(--surface)]) focus-visible:(border-[var(--accent)] ring-2 ring-[var(--accent-soft)])"
        >
          <BraceSelect.Value class="truncate data-[placeholder]:text-[var(--subtle)]" />
          <BraceSelect.Icon class="text-[var(--muted)] transition-transform duration-150 data-[popup-open]:rotate-180">
            <span class="i-lucide-chevrons-up-down block size-3.5" />
          </BraceSelect.Icon>
        </BraceSelect.Trigger>
        <BraceSelect.Portal>
          <BraceSelect.Positioner
            side="bottom"
            align="start"
            sideOffset={6}
            alignItemWithTrigger={false}
            class="z-[60] outline-none"
          >
            <BraceSelect.Popup class="min-w-[var(--anchor-width)] origin-top data-[side=top]:origin-bottom rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface-elevated)] p-1 text-[var(--ink)] shadow-[0_10px_28px_rgba(0,0,0,0.22)] [transition-property:opacity,transform] duration-160 ease-out data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5">
              <BraceSelect.List class="outline-none">
                <For each={props.options}>
                  {(option) => (
                    <BraceSelect.Item
                      value={option.value}
                      disabled={option.disabled}
                      class="relative flex cursor-pointer items-center justify-between gap-3 rounded-[6px] px-2.5 py-1.5 font-mono text-[12.5px] text-[var(--muted)] outline-none select-none transition-colors data-[disabled]:(cursor-not-allowed opacity-40) data-[highlighted]:(bg-[var(--surface)] text-[var(--ink)]) data-[selected]:(font-medium text-[var(--ink)])"
                    >
                      <BraceSelect.ItemText>{option.label}</BraceSelect.ItemText>
                      <BraceSelect.ItemIndicator class="flex items-center text-[var(--accent)]">
                        <span class="i-lucide-check block size-3.5" />
                      </BraceSelect.ItemIndicator>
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
