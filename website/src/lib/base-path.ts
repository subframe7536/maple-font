function normalizeBasePath(raw: string | undefined): string {
  const value = (raw ?? '/').trim()
  if (!value || value === '/') {
    return '/'
  }
  const withLeading = value.startsWith('/') ? value : `/${value}`
  return withLeading.endsWith('/') ? withLeading : `${withLeading}/`
}

/** Normalized Vite base path with leading and trailing slash (e.g. `/` or `/maple-font/`). */
export const BASE_PATH = normalizeBasePath(import.meta.env.BASE_URL)

/** Base path without trailing slash for router config (e.g. `` or `/maple-font`). */
export const ROUTER_BASE = BASE_PATH === '/' ? '' : BASE_PATH.slice(0, -1)

/** Prefix an app- or public-root path with `BASE_PATH`. */
export function withBase(path: string): string {
  if (!path || path.startsWith('http://') || path.startsWith('https://') || path.startsWith('#')) {
    return path
  }
  const clean = path.startsWith('/') ? path.slice(1) : path
  return `${BASE_PATH}${clean}`
}

/** Remove `ROUTER_BASE` from a browser pathname so locale/route helpers see app-relative paths. */
export function stripBase(pathname: string): string {
  if (!ROUTER_BASE) {
    return pathname || '/'
  }
  if (pathname === ROUTER_BASE || pathname === BASE_PATH) {
    return '/'
  }
  if (pathname.startsWith(BASE_PATH)) {
    return `/${pathname.slice(BASE_PATH.length)}`
  }
  return pathname || '/'
}
