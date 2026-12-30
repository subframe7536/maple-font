import type { JSX } from '@solidjs/web'
import { For, Show, createMemo, createSignal, onSettled } from 'solid-js'

import { useI18n } from '../../i18n'

type ClientOs = 'mac' | 'win' | 'linux'

interface PlatformItem {
  id: ClientOs
  label: string
  descKey: 'choose.manualMac' | 'choose.manualWin' | 'choose.manualLinux'
}

const DEFAULT_PLATFORMS: readonly PlatformItem[] = [
  { id: 'mac', label: 'macOS', descKey: 'choose.manualMac' },
  { id: 'win', label: 'Windows', descKey: 'choose.manualWin' },
  { id: 'linux', label: 'Linux', descKey: 'choose.manualLinux' },
]

function detectClientOs(): ClientOs | null {
  if (typeof navigator === 'undefined') return null
  const nav = navigator as Navigator & { userAgentData?: { platform?: string } }
  const ua = (nav.userAgent || '').toLowerCase()
  const platform = (nav.userAgentData?.platform || nav.platform || '').toLowerCase()

  // Ignore mobile OSes so they do not falsely highlight desktop Linux/macOS cards.
  if (ua.includes('android') || ua.includes('iphone') || ua.includes('ipad') || ua.includes('ipod')) {
    return null
  }
  if (platform.includes('mac') || ua.includes('mac os')) return 'mac'
  if (platform.includes('win') || ua.includes('windows')) return 'win'
  if (platform.includes('linux') || platform.includes('cros') || ua.includes('linux') || ua.includes('x11')) {
    return 'linux'
  }
  return null
}

export function ManualInstallGrid(): JSX.Element {
  const { t } = useI18n()
  const [currentOs, setCurrentOs] = createSignal<ClientOs | null>(null)

  onSettled(() => {
    setCurrentOs(detectClientOs())
  })

  const orderedPlatforms = createMemo(() => {
    const os = currentOs()
    if (!os) return DEFAULT_PLATFORMS
    const active = DEFAULT_PLATFORMS.find((item) => item.id === os)
    if (!active) return DEFAULT_PLATFORMS
    return [active, ...DEFAULT_PLATFORMS.filter((item) => item.id !== os)]
  })

  return (
    <div class="grid grid-cols-1 gap-4 md:grid-cols-3 md:gap-5">
      <For each={orderedPlatforms()}>
        {(item) => {
          const isCurrent = () => currentOs() === item.id
          return (
            <div
              data-current-os={isCurrent() ? 'true' : undefined}
              class={[
                'space-y-2.5 rounded-md border p-5 transition-colors sm:p-6',
                isCurrent()
                  ? 'border-accent/45 bg-accent/[0.04]'
                  : 'border-border bg-surface',
              ]}
            >
              <div class="flex items-center justify-between gap-2">
                <h4 class="m-0 font-mono text-sm font-bold text-ink">{item.label}</h4>
                <Show when={isCurrent()}>
                  <span
                    aria-hidden="true"
                    class="size-1.5 shrink-0 rounded-full bg-accent"
                  />
                </Show>
              </div>
              <p class="m-0 font-mono text-xs font-light leading-relaxed text-muted">
                {t(item.descKey)}
              </p>
            </div>
          )
        }}
      </For>
    </div>
  )
}
