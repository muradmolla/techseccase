.PHONY: up down build restart logs purge-db shell-api shell-db test test-file

# ── Start / stop ──────────────────────────────────────────────────────────────
up:
	docker compose up -d

build:
	docker compose up --build -d

down:
	docker compose down

restart:
	docker compose down && docker compose up -d

# ── Logs ──────────────────────────────────────────────────────────────────────
logs:
	docker compose logs -f

logs-api:
	docker compose logs -f api

logs-bank:
	docker compose logs -f bank001 bank002 bank003

# ── Database ──────────────────────────────────────────────────────────────────
# Wipe PostgreSQL volume and all bank in-memory state (containers restarted fresh)
purge-db:
	docker compose down -v
	@echo "All volumes removed. Run 'make build' to start fresh."

# ── Shells ────────────────────────────────────────────────────────────────────
shell-api:
	docker compose exec api bash

shell-db:
	docker compose exec postgres psql -U teamsec -d metadata_db

shell-warehouse:
	docker compose exec postgres psql -U teamsec -d warehouse_db

# ── Tests ─────────────────────────────────────────────────────────────────────
test:
	docker compose run --rm api pytest tests/ -v -m "not large_file"

test-api:
	docker compose run --rm api pytest tests/test_api.py -v

test-file:
	docker compose run --rm api pytest tests/test_large_file.py -v -s

# Run a specific test by name, e.g.: make test-k k=TestSync
test-k:
	docker compose run --rm api pytest tests/ -v -k "$(k)"
