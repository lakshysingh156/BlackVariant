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

- **Surfaces:** `--bv-bg`, `--bv-surface`, `--bv-surface-2`, `--bv-surface-3`,
  `--bv-surface-hover`. Near-black charcoal layers, lowest to highest.
- **Ink:** `--bv-fg`, `--bv-muted`, `--bv-subtle`, `--bv-disabled`.
- **Lines and atmosphere:** `--bv-border`, `--bv-border-strong` (1px
  hairlines), `--bv-highlight`, `--bv-grid-dot`, and ember-toned terrain behind
  the workspace.
- **Accent:** `--bv-accent` (warm signal orange), `--bv-accent-hover`,
  `--bv-accent-ink`, `--bv-accent-soft`, `--bv-accent-glow`. Reserved for
  selection, links and information. Filled primary actions use the warm
  amber `--bv-primary-bg` / `--bv-primary-bg-hover` / `--bv-primary-fg`.
- **Semantic:** `--bv-success`, `--bv-warning`, `--bv-danger` with `-soft`
  fills and hover/ink pairs, plus `--bv-neutral-soft`. Verdict mapping: pass
  → success, regression → danger, flaky → warning, improved → accent.
- **Radius:** `xs` 3, `sm` 4, `md` 6, `lg` 10, `xl` 14, `2xl` 18, `full`.
  Controls, inputs, badges and tabs stay at or below 6px. Tiles, cards and
  overlays use 10-18px.
- **Spacing:** 4px grid (`--bv-space-1` … `--bv-space-24`).
- **Type:** Inter for every interface text. Geist Mono only for ids, tool
  arguments, code, diffs, tabular values and small tracked meta labels.
- **Controls:** heights 28 / 32 / 42 (`--bv-control-sm|md|lg`).
- **Motion:** 120ms / 200ms / 420ms, `cubic-bezier(0.2, 0, 0, 1)` and
  `cubic-bezier(0.16, 1, 0.3, 1)`. The signal grid drifts slowly behind the
  interface; page entrances and reveals stay brief. All animations collapse under
  `prefers-reduced-motion: reduce`.
- **Marketing surfaces:** product stories use numbered editorial rows with a
  real interface example, not a row of feature cards. The replay example uses
  underlined tabs to keep the verdict, trace and CI output in one focused frame.

## Typography

- Base size is 13px; secondary UI text is 12px, badges 11px.
- Tracked mono is reserved for meta: page eyebrows, stat tile labels, sidebar
  group labels, form/section labels and the editor panel label (10-11px
  uppercase with 0.1-0.15em tracking). Everything else - titles, rows,
  buttons, nav items, copy - stays natural-case Inter.
- Use `tabular-nums` (`.bv-tnum`) for aligned numeric columns.

## Surface treatment

- Pages sit on `--bv-bg` with a fixed `ConsoleBackdrop` behind the shell: an
  inline SVG dot matrix and radial accent glow (no CSS gradients or shadows).
- Stat tiles, cards and panels use `--bv-surface` with a 1px `--bv-border`
  and a `--bv-border-strong` top edge.
- Verdicts are pills: full-radius soft-fill badges with an optional 6px dot.

## Canonical components (`src/design/`)

Reuse these. If a primitive is missing, add it here, add a panel to the sheet
and document it below.

- **Button** - variants `primary`, `secondary` (default), `ghost`, `danger`;
  sizes `sm`, `md`, `lg`; `loading` shows a CSS spinner and sets `aria-busy`;
  defaults to `type="button"`.
- **Badge** - tones `neutral`, `accent`, `success`, `warning`, `danger`;
  pill shape; `dot` adds a 6px live-state marker; `mono` for model and id
  values.
- **Input**, **Field** - label wiring through `htmlFor`, hint and error ids
  through `aria-describedby`, error rendered with `role="alert"` and
  `aria-invalid`. `Input` supports `leading` adornment and `inputSize`.
- **Table**, `THead`, `TBody`, `Tr`, `Th`, `Td` - rounded bordered frame,
  sticky header, hairline rows, hover highlight with a 2px accent bar when
  `interactive`, `mono` and `numeric` cell options, required accessible
  `label`.
- **Tabs** - Radix tabs. Segmented pill track (`--bv-surface` with 3px
  padding). Active is `--bv-surface-3` with `--bv-fg`; inactive is muted.
  Arrow keys move between triggers.
- **Tooltip** - Radix tooltip on `--bv-surface-3`, no arrow, 300ms default
  delay (tests pass `delayDuration={0}`).
- **Dialog** - Radix dialog with overlay, centred panel, labelled close
  button, Escape and focus trap from Radix.
- **DropdownMenu** + **DropdownTrigger** - Radix dropdown menu with optional
  label, separators, shortcuts, danger and disabled items, selected marker.
- **Kbd**, **LogoMark**, **Wordmark**, **ThemeToggle** - lower-level chrome.
  LogoMark is two overlapping tiles in the accent colour. ThemeToggle's
  accessible name describes the action ("Switch to light theme").

## Rules

- No CSS gradients, box shadows, backdrop filters, text shadows or blur.
  Guarded by `src/styles/guard.test.ts`, which fails on any occurrence in
  source CSS or TSX. Inline SVG fills/paints (for example the dot matrix and
  radial glow in `ConsoleBackdrop.tsx`) are the only sanctioned way to add
  atmosphere.
- No emoji, stock illustrations, hero sections, icon feature-card grids or
  placeholder copy in product surfaces.
- Colour contrast is enforced by `src/styles/tokens.test.ts`: text pairs meet
  WCAG AA (4.5:1) on `bg`, `surface` and `surface-2` in both themes; status
  dots and the focus ring meet 3:1.
- Every interactive element shows the shared `:focus-visible` ring
  (`--bv-focus-ring`, 2px, 2px offset).
- Dense tables over card grids. Real empty, loading and error states. Marketing
  feature stories use editorial rows; dashboard metrics use a ruled strip.

## Icons

Inline SVG components in `src/design/icons.tsx` with 16px default size,
`aria-hidden` and `focusable="false"`. Add new icons there; no icon packs
until one is approved in the dependency list.
