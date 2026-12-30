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
    <div class={['space-y-1.5', props.class]}>
      {props.label && (
        <span class="block font-mono text-xs font-medium uppercase tracking-wider text-subtle">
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
          class="flex h-9 w-full cursor-pointer items-center justify-between gap-2 rounded-sm border border-border-strong bg-surface-elevated px-3 font-mono text-xs text-ink shadow-control outline-none select-none transition-colors hover:(border-ink/30 bg-surface) focus-visible:(border-accent ring-2 ring-accent-soft)"
        >
          <BraceSelect.Value class="truncate data-[placeholder]:text-subtle" />
          <BraceSelect.Icon class="text-muted transition-transform duration-150 data-[popup-open]:rotate-180">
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
            <BraceSelect.Popup class="min-w-$anchor-width origin-top data-[side=top]:origin-bottom rounded-md border border-border-strong bg-surface-elevated p-1 text-ink shadow-pop [transition-property:opacity,transform] duration-160 ease-out data-[starting-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[starting-style]:-translate-y-1.5 data-[side=top]:data-[starting-style]:translate-y-1.5 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=bottom]:data-[ending-style]:-translate-y-1.5 data-[side=top]:data-[ending-style]:translate-y-1.5">
              <BraceSelect.List class="outline-none">
                <For each={props.options}>
                  {(option) => (
                    <BraceSelect.Item
                      value={option.value}
                      disabled={option.disabled}
                      class="relative flex cursor-pointer items-center justify-between gap-3 rounded-sm px-2.5 py-1.5 font-mono text-xs text-muted outline-none select-none transition-colors data-[disabled]:(cursor-not-allowed opacity-40) data-[highlighted]:(bg-surface text-ink) data-[selected]:(font-medium text-ink)"
                    >
                      <BraceSelect.ItemText>{option.label}</BraceSelect.ItemText>
                      <BraceSelect.ItemIndicator class="flex items-center text-accent-ink">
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
