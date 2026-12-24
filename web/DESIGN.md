# Web design system

House rules and the canonical component catalog for the Blackvariant web UI.
Read this before adding or restyling any component.

**This document and the `/__design` sheet are a pair.** The route
(`src/pages/DesignLanguage.tsx`) is the living reference: it renders every
token and primitive from the real modules. This file is the written contract.
If you change a primitive or a token, update both: the module in `src/design/`
and its panel in the sheet.

## The sheet

- Route: `/__design`. The product console lives at `/` and `/runs`; the sheet
  is linked from the console sidebar and is not part of the product flow.
- No backend, no auth. Run `npm run dev` in `web/` and open
  `http://localhost:5173/__design`.

## Source of truth

| Concern                                              | Lives in                                      |
| ---------------------------------------------------- | --------------------------------------------- |
| Colour, type, space, radius, motion, layering tokens | `src/styles/tokens.css`                       |
| Base element styles and utilities                    | `src/styles/base.css`                         |
| Primitives                                           | `src/design/*.tsx` with sibling `.module.css` |
| Theme controller                                     | `src/lib/theme.ts`                            |
| The living sheet                                     | `src/pages/DesignLanguage.tsx`                |

Tokens use the `--bv-*` prefix. Components consume variables and never
hardcode colour values. The pre-paint script in `public/theme-boot.js` applies the
stored theme (`localStorage["bv-theme"]`, dark by default) before first paint.

## Tokens

- **Surfaces:** `--bv-bg`, `--bv-surface`, `--bv-surface-2`,
  `--bv-surface-3`, `--bv-surface-hover`. Near-black layers, lowest to
  highest.
- **Ink:** `--bv-fg`, `--bv-muted`, `--bv-subtle`, `--bv-disabled`.
- **Lines:** `--bv-border`, `--bv-border-strong` (hairlines, 1px).
- **Accent:** `--bv-accent`, `--bv-accent-hover`, `--bv-accent-ink`,
  `--bv-accent-soft`. Reserved for selection, links and information.
  Primary actions use neutral `--bv-primary-bg` / `--bv-primary-fg`.
- **Semantic:** `--bv-success`, `--bv-warning`, `--bv-danger` with `-soft`
  fills and hover/ink pairs. Verdict mapping: pass → success,
  regression → danger, flaky → warning, improved → accent.
- **Radius:** `xs` 2, `sm` 4, `md` 6, `lg` 8, `xl` 12, `2xl` 14,
  `full`. Controls and inputs never exceed 6px. Tiles, dialogs and the table
  frame use 12–14px.

  Deviation from the product spec's "radius 6px or less" for containers:
  tiles and overlays use Superlog's 12–14px container radius to match the
  reference look. Controls, inputs, badges and tabs stay at or below 6px.
  Reverting is a one-token change (`--bv-radius-xl`, `--bv-radius-2xl`).

- **Spacing:** 4px grid (`--bv-space-1` … `--bv-space-24`).
- **Type:** Inter for every interface text. Geist Mono only for ids, tool
  arguments, code, diffs and genuinely tabular values (`.bv-mono`).
- **Controls:** heights 28 / 32 / 40 (`--bv-control-sm|md|lg`).
- **Motion:** 110ms / 180ms, `cubic-bezier(0.2, 0, 0, 1)`. All animations
  collapse under `prefers-reduced-motion: reduce`.

## Typography

- Base size is 13px; secondary UI text is 12px, badges 11px.
- Natural-case labels only. **Never uppercase + tracked monospace chrome.**
  Quiet labels use size, weight and colour (`--bv-muted` / `--bv-subtle`).
- Use `tabular-nums` (`.bv-tnum`) for aligned numeric columns.

## Canonical components (`src/design/`)

Reuse these. If a primitive is missing, add it here, add a panel to the sheet
and document it below.

- **Button** — variants `primary`, `secondary` (default), `ghost`, `danger`;
  sizes `sm`, `md`, `lg`; `loading` shows a CSS spinner and sets `aria-busy`;
  defaults to `type="button"`.
- **Badge** — tones `neutral`, `accent`, `success`, `warning`, `danger`;
  `dot` mode drops the fill for live state; `mono` for model and id values.
- **Input**, **Field** — label wiring through `htmlFor`, hint and error ids
  through `aria-describedby`, error rendered with `role="alert"` and
  `aria-invalid`. `Input` supports `leading` adornment and `inputSize`.
- **Table**, `THead`, `TBody`, `Tr`, `Th`, `Td` — bordered frame, sticky
  header, hairline rows, hover highlight when `interactive`, `mono` and
  `numeric` cell options, required accessible `label`.
- **Tabs** — Radix tabs. No track, no shadow. Active is `--bv-surface-3`
  with `--bv-fg`; inactive is muted. Arrow keys move between triggers.
- **Tooltip** — Radix tooltip on `--bv-surface-3`, no arrow, 300ms default
  delay (tests pass `delayDuration={0}`).
- **Dialog** — Radix dialog with overlay, centred panel, labelled close
  button, Escape and focus trap from Radix.
- **DropdownMenu** + **DropdownTrigger** — Radix dropdown menu with optional
  label, separators, shortcuts, danger and disabled items, selected marker.
- **Kbd**, **LogoMark**, **Wordmark**, **ThemeToggle** — lower-level chrome.
  ThemeToggle's accessible name describes the action ("Switch to light
  theme").

## Rules

- No gradients, box shadows, backdrop filters, text shadows or blur. Guarded
  by `src/styles/guard.test.ts`, which fails on any occurrence in source CSS
  or TSX.
- No emoji, stock illustrations, hero sections, icon feature-card grids or
  placeholder copy in product surfaces.
- Colour contrast is enforced by `src/styles/tokens.test.ts`: text pairs meet
  WCAG AA (4.5:1) on `bg`, `surface` and `surface-2` in both themes; status
  dots and the focus ring meet 3:1.
- Every interactive element shows the shared `:focus-visible` ring
  (`--bv-focus-ring`, 2px, 2px offset).
- Dense tables over card grids. Real empty, loading and error states.

## Icons

Inline SVG components in `src/design/icons.tsx` with 16px default size,
`aria-hidden` and `focusable="false"`. Add new icons there; no icon packs
until one is approved in the dependency list.
