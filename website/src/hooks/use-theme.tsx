import type { JSX } from '@solidjs/web'
import { createContext, createSignal, flush, onSettled, useContext } from 'solid-js'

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
  onSettled(() => {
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
    return () => media.removeEventListener('change', handleChange)
  })

  const toggleTheme = () => {
    const next: Theme = theme() === 'dark' ? 'light' : 'dark'
    if (
      typeof document === 'undefined' ||
      typeof document.startViewTransition !== 'function' ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      setTheme(next)
      applyTheme(next)
      return
    }

    const cx = window.innerWidth / 2
    const cy = window.innerHeight / 2
    const radius = Math.hypot(cx, cy)
    const root = document.documentElement
    root.classList.add('theme-transitioning')

    const transition = document.startViewTransition(() => {
      setTheme(next)
      applyTheme(next)
      flush()
    })

    transition.ready
      .then(() => {
        root.animate(
          {
            clipPath: [
              `circle(0px at ${cx}px ${cy}px)`,
              `circle(${radius}px at ${cx}px ${cy}px)`,
            ],
          },
          {
            duration: 520,
            easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
            pseudoElement: '::view-transition-new(root)',
          },
        )
      })
      .catch(() => {
        // Ignore aborted transitions triggered by rapid toggles.
      })

    transition.finished.finally(() => {
      root.classList.remove('theme-transitioning')
    })
  }

  return <ThemeContext value={{ theme, toggleTheme }}>{props.children}</ThemeContext>
}

export function useSiteTheme(): ThemeContextValue {
  return useContext(ThemeContext)
}
