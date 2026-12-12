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
PLAN ?= S7 S1 S1 S7 S1 S1 S7 S1 S1
EVIDENCE ?=
# make demo (M3 + M4 na jednym stosie): nakładka S1, profile z AI i mało zamówień, żeby dane startowe
# nie zajęły wolumenu WAL 192 MiB (pełne 200 000 zamówień to ok. 139 MB WAL — chaos/README.md).
DEMO_COMPOSE_FILE := docker-compose.yml:chaos/compose.s1.yml
DEMO_PROFILES := core,monitoring,ai
DEMO_ORDERS ?= 5000
# Polecenia części AI w kontenerze ai-predictor (te same wersje bibliotek co w usłudze; sieć net-mgmt,
# bo Prometheus nie ma portu na hoście). Kod z drzewa roboczego jest montowany w miejsce kodu z obrazu.
AI_RUN = $(COMPOSE) run --rm --no-deps --user "$$(id -u):$$(id -g)" -e HOME=/tmp \
  -v ./ai:/srv -v ./evidence:/evidence ai-predictor

.PHONY: help init up down seed status backup failover restore chaos test demo ai-collect ai-export ai-train ai-plot

help: ## lista poleceń
	@awk 'BEGIN { FS = ":.*## " } /^[a-z-]+:.*## / { printf "  make %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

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

demo: export COMPOSE_FILE := $(DEMO_COMPOSE_FILE)
demo: export COMPOSE_PROFILES := $(DEMO_PROFILES)
demo: ## M3+M4 na jednym stosie (docs/M3-M4-demo.md): USUWA wolumeny, nakładka S1, core+monitoring+ai, mały seed
	$(COMPOSE) --profile '*' down -v --remove-orphans
	$(MAKE) up
	$(PYTHON) scripts/seed.py --seed $(SEED) --orders $(DEMO_ORDERS)
	@echo
	@echo "Gotowe. W każdym terminalu demo ustaw najpierw:"
	@echo "  export COMPOSE_FILE=$(DEMO_COMPOSE_FILE) COMPOSE_PROFILES=$(DEMO_PROFILES)"
	@echo "S1 uruchamiaj po co najmniej 15 min (okno cech predyktora) — docs/M3-M4-demo.md"

ai-collect: ## kampania przebiegów S1/S7 dla AI (US-39): make ai-collect [PLAN="S1 S7 …"]; potem eksport
	ai/lab/campaign.sh "$(PLAN)" ai/lab/runs
	$(MAKE) ai-export

ai-export: ## eksport zakończonych przebiegów z Prometheusa do dane.json (US-39)
	$(AI_RUN) python -m feniks_ai export --prometheus http://prometheus:9090 lab/runs

ai-train: ## trening i ewaluacja B0 i M1 (US-40, US-41): model do ai/model, dowody do evidence/US-41/<czas>
	mkdir -p evidence/US-41
	$(AI_RUN) python -m feniks_ai train lab/runs --model model \
	  --evidence /evidence/US-41/$${EVIDENCE:-$$(date -u +%Y-%m-%dT%H-%M-%SZ)}

ai-plot: ## wykresy ryzyka: make ai-plot EVIDENCE=<czas z evidence/US-41> (Python z ai/requirements-dev.txt)
	@[ -n "$(EVIDENCE)" ] || { echo "użycie: make ai-plot EVIDENCE=<katalog w evidence/US-41>" >&2; exit 2; }
	cd ai && $(PYTHON) -m feniks_ai plot --evidence ../evidence/US-41/$(EVIDENCE)
