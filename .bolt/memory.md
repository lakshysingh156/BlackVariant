# Project memory

## Product intent & audience

- Security/agent-observability product ("blackbox" style) for AI runner sessions: evidence of what happened in a run (storage redaction, runtime tool behavior, verdicts from repeated trials).
- Two surfaces: a marketing landing page and an authenticated console (sign-in + overview/shell with sidebar + topbar).

## Brand personality & voice

- Instrument-panel / evidence-led tone: leads with concrete proof points, not marketing fluff.
- Evidence chips follow a pattern: **Storage** ("traces redacted before they leave your runner"), **Runtime** ("fake tools or fail closed"), **Verdict** ("5 repeats, noise-aware").

## Visual design & UX direction

- Aesthetic: flat, calm "instrument panel" chrome — hairline dividers, brand row on divider in sidebar, topbar blending into canvas (no heavy chrome).
- Landing hero: headline + row of three evidence chips as primary proof above the fold.
- Sign-in: split layout — one side login form, other side pitch with evidence chips matching the landing treatment.
- Overview: signal/release panel with a subtle signal-grid texture backdrop echoing the landing page backdrop.
- Design contract lives in `DESIGN.md`; enforced by automated **design guard and contrast tests** in the unit suite — treat these as blocking.

## Decisions, constraints & rationale

- Frontend lives in `web/`; checks run from there: type check, lint, 189 unit tests, production build — all currently green.
- Evidence chips are a shared component/pattern reused across landing and sign-in for consistency.
- Folder is **not yet a git repo**; pushing to GitHub is pending a remote from the user.

## Open questions & assumptions

- Which GitHub remote/repo to initialize and push to — awaiting user input.
- No `.bolt/prompt` instructions exist yet; no stored secrets (none required so far).
- Assumed: overview is the default post-login destination; DESIGN.md rules apply to all new UI changes.