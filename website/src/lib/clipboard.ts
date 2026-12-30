import { createSignal, onCleanup } from 'solid-js'

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator === 'undefined' || !navigator.clipboard) {
    return false
  }
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export interface CopyFeedback {
  copiedKey: () => string | null
  copy: (key: string, text: string) => Promise<boolean>
}

export function createCopyFeedback(delayMs = 1600): CopyFeedback {
  const [copiedKey, setCopiedKey] = createSignal<string | null>(null)
  let timer: number | undefined

  onCleanup(() => {
    if (timer !== undefined && typeof window !== 'undefined') {
      window.clearTimeout(timer)
    }
  })

  const copy = async (key: string, text: string): Promise<boolean> => {
    const ok = await copyTextToClipboard(text)
    if (!ok) {
      return false
    }
    setCopiedKey(key)
    if (timer !== undefined && typeof window !== 'undefined') {
      window.clearTimeout(timer)
    }
    if (typeof window !== 'undefined') {
      timer = window.setTimeout(() => {
        timer = undefined
        setCopiedKey((curr) => (curr === key ? null : curr))
      }, delayMs)
    }
    return true
  }

  return { copiedKey, copy }
}
