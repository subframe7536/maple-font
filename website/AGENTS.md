# website/AGENTS.md

Engineering guidelines for coding agents working on the **Maple Mono website** (`website/`) — a SolidJS 2.0 + `brace-ui` + UnoCSS + Vite SSG marketing site, font selector (`/choose`), and WebAssembly font patcher (`/playground`).

This file extends the repository root [AGENTS.md](../AGENTS.md) with frontend- and SolidJS 2.0-specific conventions.

## Commands

Use Node.js 24 as in CI. Node runs the TypeScript scripts directly, so use erasable TypeScript syntax and explicit `.ts` extensions for local script imports. Run from `website/` (or prefix pnpm commands with `pnpm --dir website`):

- `pnpm run dev` — Build local font subsets (`predev`) and start Vite dev server.
- `pnpm run build:fonts` — Rebuild Latin/CJK/NF preview subsets and `cjk-*.css` via `website/scripts/build_fonts.py`. Pass `--latin-source copy|build|keep`.
- `pnpm run build:wasm` — Rebuild `src/wasm/*.wasm` (gitignored) from `crates/maple-font-wasm/`.
- `pnpm run fetch:releases` — Fetch release asset metadata (`tag`, `channel`, exact `.zip` sizes) from the GitHub API into `src/data/release-assets.json` (used in CI; skips gracefully when offline).
- `node scripts/render.ts header.html` — Render one showcase image after building fonts. Omit the filename to render all targets. Set `CHROME_PATH` if Chrome or Chromium is not detected.
- `pnpm run typecheck` — `tsrs --noEmit --fast`.
- `pnpm run build` — Run `build:fonts` (`prebuild`) and build root `/` SSG output.
- `pnpm exec vite build --base=/maple-font/` — Build GitHub Pages subpath SSG output (must stay clean alongside `/`).

Before finishing any `website/` change, run `pnpm run typecheck` and verify `pnpm exec vite build --base=/maple-font/` prerenders all 19 routes cleanly. Also run `pnpm run build:fonts` whenever rendered CJK or Nerd Font characters change, and run Ruff checks if editing `scripts/build_fonts.py`.

## Directory Map

```text
website/
├── scripts/
│   ├── build_fonts.py             # Scans source chars -> preview WOFF2 subsets & cjk-*.css
│   ├── build-wasm.ts              # Compiles maple-font-wasm into src/wasm/
│   ├── fetch-release-assets.ts    # CI GitHub API sync -> src/data/release-assets.json
│   ├── prerender-server.ts        # SSG prerender entry
│   ├── repo-assets.ts             # Vite plugin for static assets and sitemap.xml
│   ├── render.ts                  # Renders showcase images into repository resources/
│   └── image-gen/                 # Generated HTML and shared.css for the renderer
├── src/
│   ├── pages/                     # solid-file-router pages (`-[lang]/{index,choose,playground}.tsx`)
│   ├── components/                # Page sections, Playground, AppConfigCard, FontLoadingCurtain
│   │   ├── choose/                # `/choose` wizard & sticky live preview
│   │   └── ui/                    # Thin styled wrappers over `brace-ui` primitives
│   ├── data/                      # Features catalog, samples, install recipes, release snapshot
│   ├── hooks/                     # `use-font-ready.tsx`, `use-theme.tsx`
│   ├── i18n/                      # 5 locales: `en` (schema source), `zh-CN`, `zh-TW`, `ja`, `ko`
│   ├── lib/                       # Unified config, release matrix, acquisition, WASM worker, font probe
│   └── styles/                    # `theme.css` (light/dark CSS custom properties)
└── uno.config.ts                  # UnoCSS (`presetWind3`, `presetIcons`, `presetInView`)
```

## Architecture Principles

1. **Single source of truth for release & font rules**
   - `src/lib/release-matrix.ts` must stay in 1:1 parity with `scripts/task/matrix.py` (all 176 prebuilt archives) and Python's internal family-name rules (`Maple Mono [Normal] [NL] [NR|SL] [NF|NFM|NFP] [CN|TC|JP|KR]`).
   - `src/lib/font-config.ts` owns the shared config shape, URL codec, and `sessionStorage` draft keys. Never duplicate URL parsing or family-name concatenation inside components.
   - `src/lib/acquisition.ts` resolves `prebuilt` / `app-config` / `browser-build` / `cli-build`.
   - `src/data/install-recipes.ts` owns dynamic package-manager commands and app-config snippets.
2. **Default recommendation policy**
   - Recommend **static hinted TTF** by default (never Variable VF as default).
   - `en` defaults to pure Latin `Maple Mono` (`MapleMono-TTF-AutoHint.zip`); CJK locales default to `Maple Mono NF-{CN|TC|JP|KR}` (`MapleMono-NF-{LOCALE}.zip`).
3. **Privacy & progressive enhancement**
   - Custom user text stays in local `sessionStorage` only — never auto-serialized into share URLs.
   - Local font files (Compare upload, Playground offline patcher) stay strictly in browser memory.
   - Keep WASM binaries, Compare remote fonts, Nerd Font extended glyphs, and non-active CJK subsets lazy-loaded.
4. **Styling & primitives**
   - Reuse `brace-ui` primitives wrapped in `src/components/ui/` instead of hand-rolling accessible widgets.
   - Use CSS variables from `src/styles/theme.css` for both light and dark themes.
   - Preserve `font-feature-settings` / `font-variation-settings` inheritance and exact metric-guide ratios (`1020 / 740 / 550 / 0 / -300`, em `1320`).
   - Use `whitespace-pre` / `<pre>` for ASCII box-drawing and aligned terminal specimens so consecutive spaces never collapse.

## SolidJS 2.0 Best Practices (Mandatory)

Solid 2.0 is **not React** and **not Solid 1.x**. When unsure, read `node_modules/solid-js/CHEATSHEET.md` (same text as `node_modules/solid-js/skills/`).

### Imports & Setup
- Core reactivity & stores: `solid-js` (`createSignal`, `createMemo`, `createEffect`, `onSettled`, `onCleanup`, `omit`, `merge`, `For`, `Show`, `Switch`, `Match`, `Loading`, `Errored`).
- DOM/SSR runtime: `@solidjs/web` (`render`, `hydrate`, `Portal`, `dynamic`, `Dynamic`, `type JSX`). Never import `solid-js/web` or `solid-js/store`.
- Removed 1.x APIs: `onMount` → `onSettled`, `splitProps` → `omit`, `mergeProps` → `merge`, `Index` → `<For keyed={false}>`, `classList` → `class={{ ... }}` / `class={[...]}`.

### Signals, Memos & Writes
- **No top-level reactive reads in component bodies** (`STRICT_READ_UNTRACKED`). Read signals/props inside JSX, a `createMemo`, an effect's `compute` callback, an event handler, or pass an accessor.
- **Writable derived signals for locale/prop-synced defaults**: prefer `createSignal(() => derive(locale()))` over `createSignal(derive(locale()))` plus a sync `createEffect`.
- **Reads update after flush**: `setX(v); x()` still returns the previous value until the microtask flushes (or `flush()`).
- **No signal writes in owned scope** (`REACTIVE_WRITE_IN_OWNED_SCOPE`): move setters into event handlers, `onSettled`, or effect `apply` callbacks. Never wrap a top-level read in `untrack()` to silence a warning.

### Effects & Cleanup
- **`createEffect(compute, apply)` is always two-arg.** `compute` tracks dependencies; `apply` runs untracked side effects.
- **Return cleanup from `apply` (`return () => { ... }`) — do NOT call `onCleanup()` inside `apply`.** In Solid 2.0, `onCleanup` attaches to the enclosing owner, not the individual effect re-run, so cleanups stay stuck until unmount.
- **Effects never compare.** `apply` (and previous cleanup) runs every time `compute` re-runs, even for an equal return value. Wrap boolean or derived conditions in `createMemo()` before reading them inside `compute` so unchanged values skip re-execution.
- **One-shot setup & teardown**: use `onSettled(() => { ... return () => { ... } })` instead of `createEffect(() => true, ...)` or `onMount` + `onCleanup`.

### Props, Control Flow & DOM
- **Props are reactive values, not accessors.** Call accessors at the JSX boundary (`<Comp value={count()} />`) and read `props.value` in the child (never destructure `function Comp({ value })`). If a component intentionally accepts getter callbacks for performance/forwarding, document them clearly.
- **Control-flow callbacks are owners, not tracking scopes.** In `<For>`, `<Show>`, and `<Match>`, read accessor arguments inside JSX, a memo, or an effect — not at the top of the callback body.
- **Conditional classes**: prefer Solid 2.0's array/object syntax `class={['base', { active: isActive() }]}` over manual template-literal / `.join(' ')` concatenation where practical.
- **Lowercase HTML attributes & camelCase events**: use `tabindex` (not `tabIndex`), `onClick` (never reactive handler selection `onClick={cond() ? a : b}` — branch inside a stable handler).
- **Refs are functions**: `ref={el => (node = el)}` or composed `ref={[a, b]}`. Never use React-style `{ current }` ref objects.

### SSR & Hydration
- Guard browser globals (`window`, `document`, `ResizeObserver`, `IntersectionObserver`, `navigator.clipboard`, `sessionStorage`, `FontFace`) with `typeof window !== 'undefined'` or place them inside `onSettled` / `createEffect`.
- Module scope is shared across SSR requests — keep mutable state inside Providers/components, never in module globals.

## i18n Rules

- `src/i18n/en.ts` defines `RawDictionary`. All 4 other locales (`zh-CN.ts`, `zh-TW.ts`, `ja.ts`, `ko.ts`) must keep exact key parity.
- Keep brand names (`Maple Mono`, `Nerd Fonts`, `Normal`, `OpenType`) consistent, and keep product definitions concise across all locales.
- Re-run `pnpm run build:fonts` after adding CJK text so preview subsets include every new character.

## SolidJS 2 Reference & Diagnostics

- Full cheatsheet: `node_modules/solid-js/CHEATSHEET.md`.
- Dev diagnostics print `[CODE] message` plus an `in <App> › …` owner line (`STRICT_READ_UNTRACKED`, `REACTIVE_WRITE_IN_OWNED_SCOPE`, `UNCOMMITTED_INPUT_OVERWRITTEN`, `LOADING_ON_OUTSIDE_HOLD`, etc.). Always fix the root cause; never suppress a diagnostic code.
