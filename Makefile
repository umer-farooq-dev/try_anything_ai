# Commands from CLAUDE.md §5. Backend commands run inside backend/ with uv.
BACKEND = cd backend && uv run
COMPOSE = docker compose -f infra/docker/compose.yml

.PHONY: up down migrate test e2e lint typecheck schema schema-check seed assets

up:
	$(COMPOSE) up --build -d

down:
	$(COMPOSE) down

migrate:
	$(BACKEND) python manage.py migrate

test:
	$(BACKEND) pytest -q
	cd ui && npm test --if-present

e2e:
	$(BACKEND) pytest -q e2e

lint:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(BACKEND) lint-imports
	cd ui && npm run lint --if-present

typecheck:
	$(BACKEND) mypy .

schema:
	$(BACKEND) python manage.py spectacular --file ../docs/openapi.yaml --validate --fail-on-warn

schema-check:
	$(BACKEND) python manage.py spectacular --file var/openapi.yaml --validate --fail-on-warn
	diff -u docs/openapi.yaml backend/var/openapi.yaml

seed:
	$(BACKEND) python manage.py seed

assets:
	cd ui && npm ci --ignore-scripts && npm run build
