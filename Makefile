# FENIKS — polecenia operacyjne (US-19, część Must; dokument 12, rozdział 5). Pomoc: make help
# Wymagania hosta: Docker z Compose v2, Python 3.12+ (chaos/, scripts/), openssl, bash.
# Katalog sekretów: FENIKS_SECRETS_DIR (domyślnie ./secrets; tworzy go scripts/init-secrets.sh); profile:
# COMPOSE_PROFILES. Role PostgreSQL powstają przy inicjalizacji bazy (db/init/10-roles.sh), bucket — w make up.
# Cele Should (verify, failback, test-dr, reset, rotate-secrets) przeniesiono do US-61 (ADR-012).

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

export FENIKS_SECRETS_DIR ?= ./secrets
export COMPOSE_PROFILES ?= core,monitoring
COMPOSE := docker compose
PYTHON ?= python3
TYPE ?= full
SEED ?= 42
S ?=
ARGS ?=

.PHONY: help init up down seed status backup failover restore chaos test

help: ## lista poleceń
	@awk 'BEGIN { FS = ":.*## " } /^[a-z-]+:.*## / { printf "  make %-9s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

init: ## sekrety, lokalne CA i certyfikaty (scripts/init-secrets.sh; istniejących nie zmienia) i obrazy
	scripts/init-secrets.sh
	$(COMPOSE) build

up: ## magazyn kopii i bucket z Object Lock, potem pozostałe usługi; czeka na gotowość i replikację
	$(COMPOSE) up -d object-storage
	storage/create-bucket.sh
	$(COMPOSE) up -d --wait --wait-timeout 300
	@for i in $$(seq 60); do \
	  n=$$($(COMPOSE) exec -T -u postgres db-primary psql -XAtq -d postgres \
	      -c "SELECT count(*) FROM pg_stat_replication WHERE state = 'streaming'" 2>/dev/null || true); \
	  if [ "$$n" = 1 ]; then echo "Replikacja Edge → DR: streaming"; break; fi; \
	  if [ $$i -eq 60 ]; then echo "UWAGA: replika jeszcze nie odbiera WAL strumieniowo — sprawdź make status" >&2; fi; \
	  sleep 1; \
	done
	@echo "Brama: https://localhost:8443 (certyfikat lokalnego CA: $(FENIKS_SECRETS_DIR)/pki/ca.crt)"

down: ## zatrzymuje i usuwa kontenery (wolumeny z danymi zostają)
	$(COMPOSE) down --remove-orphans

seed: ## dane syntetyczne (ziarno SEED=42) i złota suma kontrolna
	$(PYTHON) scripts/seed.py --seed $(SEED)

status: ## stan usług, bramy, replikacji i kopii
	scripts/status.sh

backup: ## kopia na żądanie: make backup TYPE=full|diff
	$(COMPOSE) exec -T backup-scheduler backup.sh $(TYPE)

failover: ## RB-01 — skrypt failover: US-26 (M5)
	@echo "make failover: skrypt RB-01 (odgrodzenie Edge, promocja repliki, weryfikacja) powstaje w US-26 (M5)." >&2
	@echo "Procedura: docs/06-backup-i-dr.md, rozdział 6. Odgrodzenie w bramie już działa: scripts/gateway.sh maint edge" >&2
	@exit 2

restore: ## RB-02 — odtworzenie PITR: US-23 (M5)
	@echo "make restore: skrypt RB-02 (odtworzenie PITR) powstaje w US-23 (M5); procedura: docs/06-backup-i-dr.md." >&2
	@exit 2

chaos: ## scenariusz awarii: make chaos S=S1|S5|S6|S7 [ARGS="…"]
	@[ -n "$(S)" ] || { echo "użycie: make chaos S=S1|S5|S6|S7 [ARGS=\"…\"]" >&2; exit 2; }
	$(PYTHON) chaos/chaos.py $(S) $(ARGS)

test: ## testy pytest: repozytorium (tests/) i aplikacja (app/tests)
	$(PYTHON) -m pytest tests -ra
	@if $(PYTHON) -c 'import fastapi, psycopg' 2>/dev/null; then \
	  cd app && $(PYTHON) -m pytest -ra; \
else \
	  echo "testy aplikacji pominięte: brak zależności (python3 -m pip install -r app/requirements-dev.txt)"; \
fi
