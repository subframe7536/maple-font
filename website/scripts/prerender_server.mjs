// Prerender wrapper for solid-file-router SSG when Vite is built with a non-root --base.
// solid-file-router requests app-relative paths (e.g. "/playground") against the SSR handler,
// while @solidjs/router configured with `base` only matches paths prefixed with that base.
import { handleRequest as ssrHandleRequest } from '../dist/server/server.js'

function readBaseFromArgv() {
  for (let i = 0; i < process.argv.length; i += 1) {
    const arg = process.argv[i]
    if (arg === '--base' && process.argv[i + 1]) {
      return process.argv[i + 1]
    }
    if (arg.startsWith('--base=')) {
      return arg.slice('--base='.length)
    }
  }
  return '/'
}

function normalizeBase(raw) {
  const value = (raw ?? '/').trim()
  if (!value || value === '/') {
    return '/'
  }
  const withLeading = value.startsWith('/') ? value : `/${value}`
  return withLeading.endsWith('/') ? withLeading : `${withLeading}/`
}

const base = normalizeBase(readBaseFromArgv())
const prefix = base === '/' ? '' : base.slice(0, -1)

export function handleRequest(request) {
  if (!prefix) {
    return ssrHandleRequest(request)
  }
  const url = new URL(request.url)
  if (url.pathname !== prefix && !url.pathname.startsWith(base)) {
    url.pathname = url.pathname === '/' ? base : `${prefix}${url.pathname}`
    return ssrHandleRequest(new Request(url, request))
  }
  return ssrHandleRequest(request)
}
