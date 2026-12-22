# ADR 0003: Design system as tokens, CSS Modules and a living sheet

- Status: accepted
- Date: 2026-12-22

## Context

The product UI must feel like Linear and Superlog: dense operational screens,
calm neutral surfaces, one restrained accent, dark-first with a light theme.
The fixed stack is React, Vite, TypeScript, Radix primitives and CSS
variables for tokens. Tailwind is not in the approved stack.

The reference design contract (Superlog's `apps/web/DESIGN.md`) pairs a
written document with a `/design` route that renders every token and primitive
from the real modules so drift is visible.

## Decision

- Tokens live in `web/src/styles/tokens.css` as `--bv-*` CSS variables on
  `:root` (dark) and overridden on `:root[data-theme="light"]`.
- Components are built on Radix primitives with CSS Modules in
  `web/src/design/`.
- A living sheet at `/__design` renders every token and primitive from those
  modules. It pairs with `web/DESIGN.md`.
- Contrast is a unit test (`src/styles/tokens.test.ts`), not a review habit.
- A guard test (`src/styles/guard.test.ts`) fails the build if source CSS or
  TSX introduces gradients, box shadows, backdrop filters, text shadows or
  blur filters.

## Consequences

- No utility-class sprawl; each primitive owns its styles in one module.
- Any new primitive must be added to the sheet and `web/DESIGN.md` in the same
  change.
- The token test must be updated deliberately if a palette changes.
