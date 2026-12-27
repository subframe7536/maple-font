import { Tabs as BraceTabs } from 'brace-ui/tabs'
import type { JSX } from '@solidjs/web'

export const TabsRoot = BraceTabs.Root
export const TabsPanel = BraceTabs.Panel

export interface PillTabsListProps {
  children?: JSX.Element
  title?: string
  class?: string
}

export function PillTabsList(props: PillTabsListProps): JSX.Element {
  return (
    <BraceTabs.List class={`pill-track ${props.class ?? ''}`} title={props.title}>
      <BraceTabs.Indicator class="pill-tab-indicator" />
      {props.children}
    </BraceTabs.List>
  )
}

export interface PillTabProps {
  value: string
  children?: JSX.Element
  class?: string
}

export function PillTab(props: PillTabProps): JSX.Element {
  return (
    <BraceTabs.Tab value={props.value} class={`pill-tab ${props.class ?? ''}`}>
      {props.children}
    </BraceTabs.Tab>
  )
}
