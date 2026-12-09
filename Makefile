# FENIKS — polecenia operacyjne (US-19, część Must; dokument 12, rozdział 5). Pomoc: make help
# Wymagania hosta: Docker z Compose v2, Python 3.12+ (chaos/, scripts/), openssl, bash.
# Katalog sekretów: FENIKS_SECRETS_DIR (domyślnie ./secrets); profile: COMPOSE_PROFILES.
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

init: ## sekrety, lokalne CA i certyfikaty (FENIKS_SECRETS_DIR) oraz budowa obrazów
	@if [ -e "$(FENIKS_SECRETS_DIR)" ]; then \
	  echo "init: $(FENIKS_SECRETS_DIR) już istnieje — sekrety zostają bez zmian"; \
else \
	  tests/infra/make-test-secrets.sh "$(FENIKS_SECRETS_DIR)"; \
fi
	$(COMPOSE) build

up: ## uruchamia profile core i monitoring, role i bucket z Object Lock; czeka na gotowość
	$(COMPOSE) up -d
	tests/infra/lab/bootstrap.sh
	$(COMPOSE) up -d --wait --wait-timeout 300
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
