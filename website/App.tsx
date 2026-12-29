import '@unocss/reset/tailwind.css'
import 'uno.css'
import './src/styles/theme.css'

import type { JSX } from '@solidjs/web'
import { announceRoutes } from 'solid-file-router'

import { Router } from './src/router'

export default function App(): JSX.Element {
  announceRoutes()
  return <Router>{(props) => <>{props.children}</>}</Router>
}
