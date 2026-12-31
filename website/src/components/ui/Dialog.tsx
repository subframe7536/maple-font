import { Dialog as BraceDialog } from 'brace-ui/dialog'
import type { JSX } from '@solidjs/web'

import { useI18n } from '../../i18n'

export const DialogRoot = BraceDialog.Root
export const DialogTrigger = BraceDialog.Trigger
export const DialogClose = BraceDialog.Close

export interface DialogContentProps {
  title: string
  hideTitle?: boolean
  badge?: string
  description?: string
  children?: JSX.Element
  size?: 'menu' | 'features' | 'export'
  class?: string
  style?: JSX.CSSProperties
}

const dialogWidths = {
  menu: 'max-w-[360px]',
  features: 'max-w-[520px]',
  export: 'max-w-[660px]',
} as const

export function DialogContent(props: DialogContentProps): JSX.Element {
  const { t } = useI18n()
  return (
    <BraceDialog.Portal>
      <BraceDialog.Backdrop class="fixed inset-0 z-50 bg-backdrop backdrop-blur-[3px] transition-opacity duration-180 ease-out data-[starting-style]:opacity-0 data-[ending-style]:opacity-0" />
      <BraceDialog.Viewport class="fixed inset-0 z-50 flex flex-col items-center overflow-y-auto p-4 sm:p-6">
        <BraceDialog.Popup
          class={[
            'relative my-auto w-full shrink-0 rounded-lg border border-border-strong bg-surface-elevated p-4 font-mono text-ink shadow-dialog outline-none [transition-property:opacity,transform] duration-180 ease-out data-[starting-style]:(scale-[0.97] translate-y-1.5 opacity-0) data-[ending-style]:(scale-[0.97] translate-y-1.5 opacity-0) sm:p-6',
            props.size ? dialogWidths[props.size] : 'max-w-[600px]',
            props.class,
          ]}
          style={props.style}
        >
          {props.hideTitle ? (
            <>
              <BraceDialog.Title class="sr-only">{props.title}</BraceDialog.Title>
              <BraceDialog.Close
                aria-label={t('nav.close')}
                class="absolute top-4 right-4 z-10 flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-sm text-subtle outline-none transition-colors hover:(bg-surface text-ink) focus-visible:(outline-2 outline-accent outline-offset-2) sm:top-5 sm:right-5"
              >
                <span class="i-lucide-x block text-base" />
              </BraceDialog.Close>
            </>
          ) : (
            <div
              class={[
                'mb-3 flex shrink-0 justify-between gap-3 sm:mb-5 sm:gap-4',
                props.description ? 'items-start' : 'items-center',
              ]}
            >
              <div class="min-w-0 space-y-1.5">
                <div class="flex flex-wrap items-center gap-2.5">
                  <BraceDialog.Title class="m-0 font-mono text-base font-semibold tracking-tight text-ink">
                    {props.title}
                  </BraceDialog.Title>
                  {props.badge && (
                    <span class="rounded-xs bg-accent-soft px-2 py-0.5 font-mono text-xs font-medium text-accent-ink">
                      {props.badge}
                    </span>
                  )}
                </div>
                {props.description && (
                  <BraceDialog.Description class="m-0 font-mono text-xs font-light leading-relaxed text-muted">
                    {props.description}
                  </BraceDialog.Description>
                )}
              </div>
              <BraceDialog.Close
                aria-label={t('nav.close')}
                class="-my-1 -mr-1 flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-sm text-subtle outline-none transition-colors hover:(bg-surface text-ink) focus-visible:(outline-2 outline-accent outline-offset-2)"
              >
                <span class="i-lucide-x block text-base" />
              </BraceDialog.Close>
            </div>
          )}
          {props.children}
        </BraceDialog.Popup>
      </BraceDialog.Viewport>
    </BraceDialog.Portal>
  )
}
