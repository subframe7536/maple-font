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

    const root = document.documentElement
    root.classList.add('theme-transitioning')

    const transition = document.startViewTransition(() => {
      setTheme(next)
      applyTheme(next)
      flush()
    })

    transition.ready
      .then(() => {
        // In CSS Shapes, circle(%) resolves against hypot(w, h) / sqrt(2), so from (50%, 50%)
        // the exact distance to every corner for any aspect ratio is 1 / sqrt(2) = 70.71%.
        const cornerRadius = `${(Math.ceil(Math.SQRT1_2 * 10000) / 100).toFixed(2)}%`
        root.animate(
          {
            clipPath: [
              'circle(0% at 50% 50%)',
              `circle(${cornerRadius} at 50% 50%)`,
            ],
          },
          {
            duration: 420,
            easing: 'cubic-bezier(0.4, 0, 0.2, 1)',
            fill: 'forwards',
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
