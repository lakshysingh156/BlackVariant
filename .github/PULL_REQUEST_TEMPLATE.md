## Summary

- What changed and why?

## Verification

- [ ] `uv run ruff check . && uv run ruff format --check . && uv run mypy`
- [ ] `uv run pytest`
- [ ] `cd web && npm run lint && npm run format:check && npm run typecheck && npm run test`
- [ ] `uv run bv benchmark` (if replay, checks, or verdicts changed)
