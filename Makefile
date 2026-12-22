UV ?= uv
NPM ?= npm
PYTEST ?= $(UV) run pytest

.PHONY: setup backend-setup web-setup lint typecheck test test-integration test-e2e \
	check build up down clean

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

test-integration:
	$(PYTEST) -m integration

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
