# Maple Mono Website Design System

Single source of truth for visual tokens, typography, radii, elevation, spacing, control sizing, and accessibility rules across `website/`.

All semantic tokens live in [`website/theme.css`](./theme.css) and are mapped into UnoCSS `theme.colors`, `theme.borderRadius`, and `theme.boxShadow` in [`website/uno.config.ts`](./uno.config.ts). Components must consume these utilities instead of hardcoded Tailwind palette colors, arbitrary `text-[Npx]` sizes, one-off `rounded-[Npx]` / `shadow-[...]` values, or verbose `-[var(--...)]` syntax.

## 1. Color Tokens

Warm archival-paper light theme (`:root`, `[data-surface='light']`) paired with a warm charcoal dark theme (`.dark`, `[data-surface='dark']`).

Colors with an `-rgb` channel are registered in `theme.colors` as `rgb(var(--<name>-rgb) / <alpha-value>)`, enabling native UnoCSS opacity modifiers (`bg-bg/80`, `border-danger/35`, `bg-accent/8`, etc.) without custom rules.

### Surfaces & Borders
| Utility / Token | Role |
| --- | --- |
| `bg` (`--bg`) | Primary page background (supports `/alpha`) |
| `surface` (`--surface`) | Cards, panels, preview stages (supports `/alpha`) |
| `surface-elevated` (`--surface-elevated`) | Elevated headers, popovers, dialogs, switch thumb (supports `/alpha`) |
| `border` (`--border`) | Default hairline divider (supports `/alpha`) |
| `border-strong` (`--border-strong`) | Interactive borders, inputs, dashed comparison frames (supports `/alpha`) |
| `backdrop` (`--backdrop`) | Modal dialog overlay scrim |

### Ink & Semantic Accents
| Utility / Token | Role | Light / Dark Contrast |
| --- | --- | --- |
| `ink` (`--ink`) | Primary text & headings (supports `/alpha`) | 16.4:1 / 14.9:1 on `--bg` |
| `muted` (`--muted`) | Secondary copy & labels | 5.6:1 / 6.5:1 on `--bg` |
| `subtle` (`--subtle`) | Tertiary metadata & hints (supports `/alpha`) | 4.7:1 / 5.0:1 on `--surface` |
| `accent` (`--accent`) | Decorative terracotta dots, active borders, graphic accents (supports `/alpha`) | Graphic/border only in light |
| `accent-ink` (`--accent-ink`) | Readable accent text & small icons | 5.2:1 / 8.4:1 on `--surface`, ≥4.5:1 on `--accent-soft` |
| `accent-soft` (`--accent-soft`) | Tinted accent background | — |
| `accent-line` (`--accent-line`) | Accent underline / divider | — |
| `accent-alt` (`--accent-alt`) | Modified/success glyph accent & secondary semantic highlight (supports `/alpha`) | 4.9:1 / 6.6:1 on `--surface` |
| `accent-alt-soft` (`--accent-alt-soft`) | Tinted alternate accent background | — |
| `cta-bg` / `cta-ink` / `cta-border` | Primary accent button / solid badge fill & text | 5.6:1 / 5.6:1 |
| `diff-default-bg` / `diff-default-ink` | Default preset diff highlight | — |
| `diff-normal-bg` / `diff-normal-ink` | Normal preset diff highlight & accent-alt pill text | — |
| `pill-track-*` / `pill-active-*` | Segmented control & tab track/indicator surfaces | — |
| `danger` / `danger-soft` / `danger-ink` | Error borders (`danger` supports `/alpha`), backgrounds, and text | 5.4:1 / 6.5:1 on `--danger-soft` |
| `warning` / `warning-soft` / `warning-ink` | Warning borders (`warning` supports `/alpha`), backgrounds, and text | 4.9:1 / 7.8:1 on `--warning-soft` |
| `syn-*` | Code syntax tokens (`syn-func` and `syn-type` support `/alpha`; `syn-comment` ≥4.65:1) | 4.7:1 / 4.7:1 on `--surface` (`syn-comment`) |

Rules:
- Never use raw Tailwind palette classes (`red-*`, `amber-*`, `white`, `black`) inside components.
- Use `theme.colors` utility names (`text-ink`, `bg-surface/80`, `border-danger/35`) rather than `-[var(--...)]`.
- For non-color runtime/layout CSS variables, use UnoCSS `-$var` syntax (`h-$header-height`, `min-w-$anchor-width`, `w-$active-tab-width`, `h-$accordion-panel-height`) instead of `-[var(--...)]`. Reserve `-[calc(...)]` only for expressions.
- Note: Do **not** apply `/alpha` to `-$var` utilities or to tokens without `<alpha-value>` (e.g. `accent-soft`, `accent-alt-soft`), because UnoCSS `presetWind3` silently ignores the opacity modifier. Use `bg-accent/6..10` or `bg-accent-alt/6..8` for lighter tints.
- Always pair solid accent backgrounds with `cta-ink` (`bg-cta-bg text-cta-ink`), never `bg-accent text-white`.
- Use `accent-ink` (not `accent`) for text and small inline icons so light mode meets WCAG AA (4.5:1).

## 2. Typography

All UI copy uses Maple Mono (`--font-mono` / `--font-sans`) with standard UnoCSS scale utilities:

| Utility | Size | Typical Usage |
| --- | --- | --- |
| `text-xs` | 12px | Badges, chips, eyebrows, tabs, compact toolbar controls, hints |
| `text-sm` | 14px | Buttons, card descriptions, form labels, code snippets |
| `text-base` | 16px | Body copy, section copy, editor text, medium headings |
| `text-lg` | 18px | Workbench titles, compact card headings |
| `text-xl` | 20px | Specimen emphasis, 2-char feature glyph comparisons |
| `text-2xl` | 24px | Single-char feature glyph comparisons, display accents |
| `text-3xl` | 30px | Large specimen callouts |

Exceptions:
- Fluid hero/display titles and container-query specimens may use `clamp(...)` (shared icon-demo sizing uses the `icon-demo-code` shortcut in `uno.config.ts`).
- `.cjk-ruler` in `theme.css` uses exact 5px-stepped media queries (`15 / 20 / 25 / 30px`) so the `1.2em` metric ruler lines fall on crisp integer pixels.

### Line Height (`leading-*`)
Use standard tokens instead of arbitrary decimal values:
- `leading-none` (1) — glyph cells, badges, icons
- `leading-tight` (1.25) — headings, compact single-line labels
- `leading-snug` (1.375) — dense UI strips, tight captions
- `leading-normal` (1.5) — controls, dialogs, compact cards
- `leading-relaxed` (1.625) — prose, descriptions, code blocks
- `leading-loose` (2) — spacious specimens

### Letter Spacing (`tracking-*`)
- `tracking-tighter` / `tracking-tight` — large display titles & headings
- `tracking-normal` — body & code
- `tracking-wide` / `tracking-wider` / `tracking-widest` — uppercase eyebrows, badges, and micro labels

## 3. Border Radius (Concentric Scale)

Defined in `theme.css` and mapped in `uno.config.ts`:

| Utility | Value | Usage |
| --- | --- | --- |
| `rounded-xs` | 4px | Inline code highlights, tiny tags, small sample frames |
| `rounded-inner` | 6px (`calc(var(--radius-sm) - 2px)`) | Inner indicator/item inside `p-0.5` `rounded-sm` controls |
| `rounded-sm` | 8px | Toolbar controls, inputs, `Select`, `Combobox`, `Tabs`, `SegmentedControl` |
| `rounded-md` | 12px | Popovers, nested sub-panels, feature cards |
| `rounded-lg` | 16px | Top-level cards (`specimen-card`), dialogs, floating banners |
| `rounded-full` | 9999px | Primary/secondary pill CTAs, status badges, filter chips, `Switch` |

Concentric invariant: `R_outer = R_inner + padding` (e.g. `Tabs`/`SegmentedControl`: `8px = 6px + 2px`). Never use raw `rounded-[Npx]` utilities.

## 4. Elevation / Shadows

Defined in `theme.css` and exposed in `uno.config.ts`:

| Utility | CSS Variable | Usage |
| --- | --- | --- |
| `shadow-card` | `--shadow-card` | Hairline lift on surface cards |
| `shadow-control` | `--shadow-control` | Subtle lift on `Select` triggers & active tab/segment indicators |
| `shadow-pop` | `--shadow-pop` | Dropdown popups, floating banners, drag handles |
| `shadow-dialog` | `--shadow-dialog` | Modal dialogs |

## 5. Control Heights & Shape Semantics

- `h-8` (32px) — compact toolbar controls (`Tabs`, `SegmentedControl`, header buttons, “More options”, search input)
- `h-9` (36px) — standard form controls (`Select`, `Combobox`, inline action buttons)
- `h-10` (40px) — prominent page CTAs (`pill-primary`, `pill-accent-alt`, `pill-secondary` default)

Avoid fractional control heights like `h-8.5`.

## 6. Focus & Motion

- All interactive controls must show a visible keyboard focus ring. `theme.css` provides a global `:focus-visible` fallback (`outline: 2px solid var(--accent); outline-offset: 2px;`) while component-level `focus-visible:` utilities handle tailored rings/outlines.
- Respect `prefers-reduced-motion: reduce` for animations and transitions.
