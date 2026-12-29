# Maple Mono Website Design System

Single source of truth for visual tokens, typography, radii, elevation, spacing, control sizing, and accessibility rules across `website/`.

All semantic tokens live in [`website/theme.css`](./theme.css) and utility mappings live in [`website/uno.config.ts`](./uno.config.ts). Components must consume these tokens instead of hardcoded Tailwind palette colors, arbitrary `text-[Npx]` sizes, or one-off `rounded-[Npx]` / `shadow-[...]` values.

## 1. Color Tokens

Warm archival-paper light theme (`:root`, `[data-surface='light']`) paired with a warm charcoal dark theme (`.dark`, `[data-surface='dark']`).

### Surfaces & Borders
| Token | Role |
| --- | --- |
| `--bg` | Primary page background |
| `--surface` | Cards, panels, preview stages |
| `--surface-elevated` | Elevated headers, popovers, dialogs, switch thumb |
| `--border` | Default hairline divider |
| `--border-strong` | Interactive borders, inputs, dashed comparison frames |
| `--backdrop` | Modal dialog overlay scrim |

### Ink & Semantic Accents
| Token | Role | Light / Dark Contrast |
| --- | --- | --- |
| `--ink` | Primary text & headings | 16.4:1 / 14.9:1 on `--bg` |
| `--muted` | Secondary copy & labels | 5.6:1 / 6.5:1 on `--bg` |
| `--subtle` | Tertiary metadata & hints | 4.7:1 / 5.0:1 on `--surface` |
| `--accent` | Decorative terracotta dots, active borders, graphic accents | Graphic/border only in light |
| `--accent-ink` | Readable accent text & small icons | 5.2:1 / 8.4:1 on `--surface`, ≥4.5:1 on `--accent-soft` |
| `--accent-soft` | Tinted accent background | — |
| `--sage` | Modified/success glyph accent & secondary semantic highlight | 4.9:1 / 6.6:1 on `--surface` |
| `--sage-soft` | Tinted sage background | — |
| `--cta-bg` / `--cta-ink` | Primary accent button / solid badge fill & text | 5.6:1 / 5.6:1 |
| `--cta-sage-bg` / `--cta-sage-ink` | Solid sage CTA fill & text | 7.0:1 / 6.8:1 |
| `--danger` / `--danger-soft` / `--danger-ink` | Error borders, backgrounds, and text | 5.4:1 / 6.5:1 on `--danger-soft` |
| `--warning` / `--warning-soft` / `--warning-ink` | Warning borders, backgrounds, and text | 4.9:1 / 7.8:1 on `--warning-soft` |
| `--syn-comment` | Code comments | 4.7:1 / 4.7:1 on `--surface` |

Rules:
- Never use raw Tailwind palette classes (`red-*`, `amber-*`, `white`, `black`) inside components.
- Always pair solid accent backgrounds with `--cta-ink` (`--cta-bg` + `--cta-ink`), never `bg-[var(--accent)] text-white`.
- Use `--accent-ink` (not `--accent`) for text and small inline icons so light mode meets WCAG AA (4.5:1).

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
- `h-10` (40px) — prominent page CTAs (`pill-primary`, `pill-sage`, `pill-secondary` default)

Avoid fractional control heights like `h-8.5`.

## 6. Focus & Motion

- All interactive controls must show a visible keyboard focus ring. `theme.css` provides a global `:focus-visible` fallback (`outline: 2px solid var(--accent); outline-offset: 2px;`) while component-level `focus-visible:` utilities handle tailored rings/outlines.
- Respect `prefers-reduced-motion: reduce` for animations and transitions.
