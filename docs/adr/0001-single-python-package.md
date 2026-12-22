# ADR 0001: One Python package for API, worker and CLI

- Status: accepted
- Date: 2026-12-22

## Context

The spec fixes a Python backend with an API, an arq worker, a Typer CLI and
shared domain code (trace schema, simulation, comparison, LLM provider
interface). Splitting these into several installable packages before there is
a consumer for them would slow every change.

## Decision

A single installable package, `blackvariant`, under `src/blackvariant/`, built
with hatchling and managed by uv. The CLI, API and worker are modules inside
it. The web app is a separate npm package in `web/`.

## Consequences

- One lockfile (`uv.lock`), one version, one test suite.
- Import boundaries are enforced by convention and review inside the package.
- If a second deployable needs an isolated dependency set later, we can split
  it out with a new ADR.
