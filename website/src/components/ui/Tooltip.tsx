import {
  Tooltip as BraceTooltip,
  type TooltipPositionerProps,
  type TooltipProviderProps,
  type TooltipRootProps,
  type TooltipTriggerProps,
} from 'brace-ui/tooltip'
import type { JSX } from '@solidjs/web'

export type { TooltipProviderProps, TooltipRootProps, TooltipTriggerProps }

export function TooltipProvider(props: TooltipProviderProps): JSX.Element {
  return (
    <BraceTooltip.Provider
      delay={props.delay ?? 260}
      closeDelay={props.closeDelay ?? 0}
      timeout={props.timeout ?? 400}
    >
      {props.children}
    </BraceTooltip.Provider>
  )
}

export function Tooltip(props: TooltipRootProps): JSX.Element {
  return <BraceTooltip.Root {...props} />
}

export function TooltipTrigger(props: TooltipTriggerProps): JSX.Element {
  return <BraceTooltip.Trigger {...props} />
}

export interface TooltipContentProps {
  children?: JSX.Element
  side?: TooltipPositionerProps['side']
  align?: TooltipPositionerProps['align']
  sideOffset?: TooltipPositionerProps['sideOffset']
  alignOffset?: TooltipPositionerProps['alignOffset']
  collisionPadding?: TooltipPositionerProps['collisionPadding']
  showArrow?: boolean
  class?: string
}

export function TooltipContent(props: TooltipContentProps): JSX.Element {
  return (
    <BraceTooltip.Portal>
      <BraceTooltip.Positioner
        side={props.side ?? 'top'}
        align={props.align ?? 'center'}
        sideOffset={props.sideOffset ?? 6}
        alignOffset={props.alignOffset ?? 0}
        collisionPadding={props.collisionPadding ?? 8}
        class="pointer-events-none z-[70] outline-none"
      >
        <BraceTooltip.Popup
          class={[
            'relative w-fit max-w-[260px] rounded-xs bg-ink px-2 py-1 font-mono text-[11px] leading-tight text-bg shadow-pop outline-none origin-center [transition-property:opacity,transform] duration-140 ease-out data-[instant]:transition-none data-[starting-style]:(scale-[0.96] opacity-0) data-[side=top]:data-[starting-style]:translate-y-1 data-[side=bottom]:data-[starting-style]:-translate-y-1 data-[side=left]:data-[starting-style]:translate-x-1 data-[side=right]:data-[starting-style]:-translate-x-1 data-[ending-style]:(scale-[0.96] opacity-0) data-[side=top]:data-[ending-style]:translate-y-1 data-[side=bottom]:data-[ending-style]:-translate-y-1 data-[side=left]:data-[ending-style]:translate-x-1 data-[side=right]:data-[ending-style]:-translate-x-1',
            props.class,
          ]}
        >
          {props.children}
          {(props.showArrow ?? true) && (
            <BraceTooltip.Arrow
              aria-hidden="true"
              class="size-2 rotate-45 bg-ink data-[side=top]:-bottom-1 data-[side=bottom]:-top-1 data-[side=left]:-right-1 data-[side=right]:-left-1"
            />
          )}
        </BraceTooltip.Popup>
      </BraceTooltip.Positioner>
    </BraceTooltip.Portal>
  )
}
