# Project memory

## Product intent & audience

- Security/agent-observability product ("blackbox" style) for AI runner sessions: evidence of what happened in a run (storage redaction, runtime tool behavior, verdicts from repeated trials).
- Two surfaces: marketing landing page and authenticated console (sign-in + overview/shell with sidebar + topbar; signed-in pages include Runs, Scenarios, Trends, Run detail, Compare, Scenario editor, Settings).

## Brand personality & voice

- Instrument-panel / evidence-led tone: concrete proof points over marketing fluff.
- Evidence chips pattern: **Storage** ("traces redacted before they leave your runner"), **Runtime** ("fake tools or fail closed"), **Verdict** ("5 repeats, noise-aware").

## Visual design & UX direction

- Flat, calm "instrument panel" chrome: hairline dividers, brand row on divider in sidebar, topbar blending into canvas.
- Shared signal-grid texture backdrop (landing, overview, and now console empty/error panels) unifies all surfaces.
- Landing hero: headline + three evidence chips above the fold; sign-in uses split layout (form + pitch with chips).
- Console-wide polish: shared headers, stat cards, tables, state panels; subtle hover borders on stat cards; shared styles serve all signed-in pages so quality bar applies automatically to new pages.
- Design contract in `DESIGN.md`; enforced by blocking design guard and contrast tests in the unit suite.

## Decisions, constraints & rationale

- Frontend in `web/`; checks from there: type check, lint, 189 unit tests, production build — all green after console polish pass.
- Evidence chips are a shared component reused across landing and sign-in.
- Workspace blocks git operations (commits don't persist past turn); pushing is done via Bolt's built-in GitHub integration instead.
- Target remote confirmed by user: `https://github.com/lakshysingh156/BlackVariant` — use Bolt's GitHub push/publish to ship current state.

## Open questions & assumptions

- Verify the Bolt GitHub integration push to `BlackVariant` succeeded and repo contents look right.
- Assumed: overview is default post-login destination; DESIGN.md rules apply to all new UI.
- No `.bolt/prompt` instructions exist yet; no stored secrets required so far.