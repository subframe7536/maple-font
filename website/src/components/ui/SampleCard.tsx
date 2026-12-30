import type { JSX } from '@solidjs/web'

export interface SampleCardProps {
  class?: string
  children: JSX.Element
}

export function SampleCard(props: SampleCardProps): JSX.Element {
  return (
    <div class={['specimen-card overflow-hidden', props.class]}>
      {props.children}
    </div>
  )
}

export interface SampleCardHeaderProps {
  class?: string
  children: JSX.Element
}

export function SampleCardHeader(props: SampleCardHeaderProps): JSX.Element {
  return (
    <div
      class={[
        'flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface-elevated/80 px-4 py-2.5 sm:px-6',
        props.class,
      ]}
    >
      {props.children}
    </div>
  )
}

export interface SampleCardControlsProps {
  layout?: 'flex' | 'responsive-grid'
  class?: string
  children: JSX.Element
}

export function SampleCardControls(props: SampleCardControlsProps): JSX.Element {
  const layoutClass = () =>
    props.layout === 'responsive-grid'
      ? 'grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-2.5 border-b border-border bg-surface/65 px-3.5 py-3 font-mono text-xs text-muted sm:(flex flex-wrap gap-x-6 gap-y-2.5 px-6 py-2.5)'
      : 'flex flex-wrap items-center gap-x-6 gap-y-2.5 border-b border-border bg-surface/65 px-4 py-2.5 font-mono text-xs text-muted sm:px-6'

  return (
    <div class={[layoutClass(), props.class]}>
      {props.children}
    </div>
  )
}

export interface SampleCardStageProps {
  class?: string
  surface?: 'light' | 'dark'
  style?: JSX.CSSProperties
  children: JSX.Element
}

export function SampleCardStage(props: SampleCardStageProps): JSX.Element {
  return (
    <div
      data-surface={props.surface}
      style={props.style}
      class={['p-5 sm:p-6', props.class]}
    >
      {props.children}
    </div>
  )
}
