import { Dialog as BraceDialog } from 'brace-ui/dialog'
import type { JSX } from '@solidjs/web'

export const DialogRoot = BraceDialog.Root
export const DialogTrigger = BraceDialog.Trigger
export const DialogClose = BraceDialog.Close

export interface DialogContentProps {
  title: string
  badge?: string
  description?: string
  children?: JSX.Element
  class?: string
}

export function DialogContent(props: DialogContentProps): JSX.Element {
  return (
    <BraceDialog.Portal>
      <BraceDialog.Backdrop class="fixed inset-0 z-50 bg-black/45 backdrop-blur-[3px] transition-opacity duration-180 ease-out data-[starting-style]:opacity-0 data-[ending-style]:opacity-0" />
      <BraceDialog.Viewport class="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto p-4 sm:p-6">
        <BraceDialog.Popup
          class={`relative w-full max-w-[600px] rounded-[16px] border border-[var(--border-strong)] bg-[var(--surface-elevated)] p-6 text-[var(--ink)] shadow-[0_24px_64px_rgba(0,0,0,0.28)] outline-none [transition-property:opacity,transform] duration-180 ease-out data-[starting-style]:(scale-[0.97] translate-y-1.5 opacity-0) data-[ending-style]:(scale-[0.97] translate-y-1.5 opacity-0) sm:p-7 ${props.class ?? ''}`}
        >
          <div class="mb-5 flex items-start justify-between gap-4">
            <div class="min-w-0 space-y-1.5">
              <div class="flex flex-wrap items-center gap-2.5">
                <BraceDialog.Title class="m-0 font-mono text-[16px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                  {props.title}
                </BraceDialog.Title>
                {props.badge && (
                  <span class="rounded-[6px] bg-[var(--accent-soft)] px-2 py-0.5 font-mono text-[10.5px] font-medium text-[var(--accent)]">
                    {props.badge}
                  </span>
                )}
              </div>
              {props.description && (
                <BraceDialog.Description class="m-0 font-mono text-[12px] font-light leading-[1.6] text-[var(--muted)]">
                  {props.description}
                </BraceDialog.Description>
              )}
            </div>
            <BraceDialog.Close
              aria-label="Close"
              class="-mt-1 -mr-1 flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-[8px] text-[var(--subtle)] outline-none transition-colors hover:(bg-[var(--surface)] text-[var(--ink)]) focus-visible:(outline-2 outline-[var(--accent)] outline-offset-2)"
            >
              <span class="i-lucide-x block size-4" />
            </BraceDialog.Close>
          </div>
          {props.children}
        </BraceDialog.Popup>
      </BraceDialog.Viewport>
    </BraceDialog.Portal>
  )
}
