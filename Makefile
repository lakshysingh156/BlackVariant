UV ?= uv
NPM ?= npm
PYTEST ?= $(UV) run pytest

.PHONY: setup backend-setup web-setup lint typecheck test test-cov test-integration \
	test-e2e migrate replay benchmark check build up down clean

setup: backend-setup web-setup

backend-setup:
	$(UV) sync

web-setup:
	cd web && $(NPM) ci

lint:
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	cd web && $(NPM) run lint
	cd web && $(NPM) run format:check

typecheck:
	$(UV) run mypy
	cd web && $(NPM) run typecheck

test:
	$(PYTEST)
	cd web && $(NPM) run test

# Coverage is measured across unit and integration suites together and gated
# at 85% by [tool.coverage.report] in pyproject.toml.
test-cov:
	rm -f .coverage
	$(PYTEST) -q --cov --cov-report= --cov-fail-under=0
	$(PYTEST) -m integration -q --cov --cov-report= --cov-append --cov-fail-under=0
	$(UV) run coverage report

test-integration:
	$(PYTEST) -m integration

migrate:
	$(UV) run alembic upgrade head

replay:
	$(UV) run bv replay src/blackvariant/examples/refund_scenario.yaml \
		--agent blackvariant.examples.refund_agent:replay_entrypoint \
		--fakes blackvariant.examples.refund_fakes:make_fake_world

benchmark:
	$(UV) run bv benchmark

test-e2e:
	cd web && $(NPM) run test:e2e

check: lint typecheck test

build:
	docker compose build

up:
	docker compose up -d --build

down:
	docker compose down

clean:
	docker compose down -v
