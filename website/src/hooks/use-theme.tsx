import type { JSX } from '@solidjs/web'
import { createContext, createEffect, createSignal, onCleanup, useContext } from 'solid-js'

export type Theme = 'light' | 'dark'

function applyTheme(next: Theme) {
  if (typeof document === 'undefined') {
    return
  }
  document.documentElement.classList.toggle('dark', next === 'dark')
  document.documentElement.style.colorScheme = next
}

interface ThemeContextValue {
  theme: () => Theme
  toggleTheme: () => void
}

const ThemeContext = createContext<ThemeContextValue>()

export function ThemeProvider(props: { children?: JSX.Element }): JSX.Element {
  const [theme, setTheme] = createSignal<Theme>('light')

  // Always follow OS preference on load and on live system changes; never persist manual override.
  createEffect(
    () => true,
    () => {
      if (typeof window === 'undefined') {
        return
      }
      const media = window.matchMedia('(prefers-color-scheme: dark)')
      const sync = (isDark: boolean) => {
        const next: Theme = isDark ? 'dark' : 'light'
        setTheme(next)
        applyTheme(next)
      }
      sync(media.matches)

      const handleChange = (event: MediaQueryListEvent) => sync(event.matches)
      media.addEventListener('change', handleChange)
      onCleanup(() => media.removeEventListener('change', handleChange))
    },
  )

  const toggleTheme = () => {
    const next: Theme = theme() === 'dark' ? 'light' : 'dark'
    setTheme(next)
    applyTheme(next)
  }

  return <ThemeContext value={{ theme, toggleTheme }}>{props.children}</ThemeContext>
}

export function useSiteTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error('useSiteTheme must be used inside ThemeProvider')
  }
  return ctx
}
