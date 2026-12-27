# FENIKS — polecenia operacyjne (US-19, część Must; dokument 12, rozdział 5). Pomoc: make help
# Wymagania hosta: Docker z Compose v2, Python 3.12+ (chaos/, scripts/), openssl, bash.
# Katalog sekretów: FENIKS_SECRETS_DIR (domyślnie ./secrets; tworzy go scripts/init-secrets.sh); profile:
# COMPOSE_PROFILES. Role PostgreSQL powstają przy inicjalizacji bazy (db/init/10-roles.sh), bucket — w make up.
# Cele Should (failback, reset, rotate-secrets) to US-61 (ADR-012); verify i test-dr doszły w M5, audit i test-int02 w M6.

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

export FENIKS_SECRETS_DIR ?= ./secrets
# Tryb stosu: make demo / make demo-m5 zapisują w .env pliki i profile Compose (docker compose czyta .env
# sam), więc po restarcie Dockera albo w nowym terminalu `docker compose …` i `make …` trafiają w ten sam
# stos bez ręcznego export. Zmienne środowiskowe mają pierwszeństwo przed .env (np. w scripts/dr_test.py).
STACK_ENV_PROFILES := $(shell [ -f .env ] && sed -n 's/^COMPOSE_PROFILES=//p' .env)
# Domyślne profile w osobnej zmiennej: przecinki wpisane wprost w $(or …) rozdzielają argumenty funkcji
# i zostawało samo „core”, czyli środowisko bez monitoringu (usterka D-06, wykryta testem INT-02).
DEFAULT_PROFILES := core,monitoring
export COMPOSE_PROFILES ?= $(or $(STACK_ENV_PROFILES),$(DEFAULT_PROFILES))
COMPOSE := docker compose
PYTHON ?= python3
TYPE ?= full
SEED ?= 42
S ?=
ARGS ?=
PLAN ?= S7 S1 S1 S7 S1 S1 S7 S1 S1
EVIDENCE ?=
REASON ?=
XID ?=
TARGET ?=
INCIDENT ?=
T ?=
RUNS ?= 3
# $(call stack-env,cel): zapisuje .env z COMPOSE_FILE i COMPOSE_PROFILES bieżącego celu (demo, demo-m5)
stack-env = @printf '\# Wygenerowane przez make %s — tryb stosu dla docker compose i make (usuń, by wrócić do domyślnego)\nCOMPOSE_FILE=%s\nCOMPOSE_PROFILES=%s\n' '$(1)' "$$COMPOSE_FILE" "$$COMPOSE_PROFILES" > .env
# make demo (M3 + M4 na jednym stosie): nakładka S1, profile z AI i mało zamówień, żeby dane startowe
# nie zajęły wolumenu WAL 192 MiB (pełne 200 000 zamówień to ok. 139 MB WAL — chaos/README.md).
DEMO_COMPOSE_FILE := docker-compose.yml:chaos/compose.s1.yml
DEMO_PROFILES := core,monitoring,ai,test
DEMO_ORDERS ?= 5000
# make load: żądania na sekundę (najwyżej 15) i czas trwania w sekundach
RPS ?= 5
CZAS ?= 60
# make demo-m5: standardowy stos (WAL na dysku, bez nakładki S1) z sondą zapisów kontrolnych rpo-probe
DEMO_M5_PROFILES := core,monitoring,ai,test
# Polecenia części AI w kontenerze ai-predictor (te same wersje bibliotek co w usłudze; sieć net-mgmt,
# bo Prometheus nie ma portu na hoście). Kod z drzewa roboczego jest montowany w miejsce kodu z obrazu.
AI_RUN = $(COMPOSE) run --rm --no-deps --user "$$(id -u):$$(id -g)" -e HOME=/tmp \
  -v ./ai:/srv -v ./evidence:/evidence ai-predictor

.PHONY: help init up down stop start seed status backup failover restore verify test-dr test-sec audit test-int02 dr-report chaos load test demo demo-m5 ai-collect ai-export ai-train ai-eval ai-plot

help: ## lista poleceń
	@awk 'BEGIN { FS = ":.*## " } /^[a-z0-9-]+:.*## / { printf "  make %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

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

stop: ## zatrzymuje stos bez usuwania kontenerów (także demo z WAL na tmpfs — kopia WAL zostaje na dysku)
	$(COMPOSE) stop

start: ## uruchamia zatrzymany stos (np. po restarcie Dockera) i czeka na gotowość
	$(COMPOSE) up -d --no-recreate --wait --wait-timeout 300

seed: ## dane syntetyczne (ziarno SEED=42) i złota suma kontrolna
	$(PYTHON) scripts/seed.py --seed $(SEED)

status: ## stan usług, bramy, replikacji i kopii
	scripts/status.sh

backup: ## kopia na żądanie: make backup TYPE=full|diff
	$(COMPOSE) exec -T backup-scheduler backup.sh $(TYPE)

failover: ## RB-01 — przełączenie Edge → DR po decyzji operatora: make failover REASON="AL-02 …"
	@[ -n "$(REASON)" ] || { echo 'użycie: make failover REASON="powód, np. AL-02 EdgeSiteDown"' >&2; exit 2; }
	$(PYTHON) scripts/failover.py --reason "$(REASON)"

restore: ## RB-02 — PITR: make restore XID=<xid z logu S6> [INCIDENT=<t_target>] albo TARGET="<czas UTC>"
	@[ -n "$(XID)$(TARGET)" ] || { echo 'użycie: make restore XID=<xid> [INCIDENT="…"] albo make restore TARGET="…"' >&2; exit 2; }
	$(PYTHON) scripts/restore.py $(if $(XID),--xid $(XID),--target "$(TARGET)") $(if $(INCIDENT),--incident "$(INCIDENT)")

test-dr: ## DR-01/DR-02 z pomiarem RTO/RPO, świeże środowisko na przebieg: make test-dr T=DR-01 RUNS=3
	@[ -n "$(T)" ] || { echo 'użycie: make test-dr T=DR-01|DR-02 [RUNS=3]' >&2; exit 2; }
	$(PYTHON) scripts/dr_test.py $(T) --runs $(RUNS)

test-sec: ## SEC-01, 02, 04, 10, 12 na żywo i SEC-06 (pytest); dowody w evidence/SEC/<czas>
	@d=evidence/SEC/$$(date -u +%Y-%m-%dT%H-%M-%SZ); mkdir -p $$d; rc=0; \
	tests/security/check-sec.sh $$d > $$d/check-sec.txt 2>&1 || rc=$$?; cat $$d/check-sec.txt; \
	$(PYTHON) -m pytest tests/security -ra > $$d/sec06-pytest.txt 2>&1 || rc=$$?; tail -3 $$d/sec06-pytest.txt; \
	(cd $$d && { shasum -a 256 *.txt 2>/dev/null || sha256sum *.txt; } > SHA256SUMS); echo "Dowody: $$d"; exit $$rc

audit: ## US-33 — przegląd konfiguracji działającego środowiska (docs/15); dowody w evidence/US-33/<czas>
	$(PYTHON) scripts/config_review.py

test-int02: ## INT-02 — środowisko od zera w kontenerze z pustym Dockerem, limit 15 min; dowody w evidence/INT-02
	tests/infra/int-02.sh --kontener

dr-report: ## US-51 — statystyki RTO/RPO z evidence/DR-0*/ (tabela do dokumentu 06, wykres) → evidence/DR-analiza
	$(PYTHON) scripts/dr_report.py

verify: ## RB-05 — pgbackrest verify i test odtworzenia z walidacją danych (evidence/RB-05)
	$(PYTHON) scripts/verify_backup.py

chaos: ## scenariusz awarii: make chaos S=S1|S5|S6|S7 [ARGS="…"]
	@[ -n "$(S)" ] || { echo "użycie: make chaos S=S1|S5|S6|S7 [ARGS=\"…\"]" >&2; exit 2; }
	$(PYTHON) chaos/chaos.py $(S) $(ARGS)

load: ## ruch syntetyczny przez bramę: make load [RPS=5] [CZAS=60]; CZAS=0 — do Ctrl+C
	$(PYTHON) scripts/loadgen.py --rps $(RPS) --czas-s $(CZAS)

test: ## testy pytest: repozytorium (tests/) i aplikacja (app/tests)
	$(PYTHON) -m pytest tests -ra
	@if $(PYTHON) -c 'import fastapi, psycopg' 2>/dev/null; then \
	  cd app && $(PYTHON) -m pytest -ra; \
else \
	  echo "testy aplikacji pominięte: brak zależności (python3 -m pip install -r app/requirements-dev.txt)"; \
fi

demo: export COMPOSE_FILE := $(DEMO_COMPOSE_FILE)
demo: export COMPOSE_PROFILES := $(DEMO_PROFILES)
demo: ## M3+M4+M5 na jednym stosie (docs/M3-M4-M5-demo.md): USUWA wolumeny, nakładka S1, AI, rpo-probe, mały seed
	$(call stack-env,demo)
	$(COMPOSE) --profile '*' down -v --remove-orphans
	-docker volume ls -q --filter label=feniks.pitr=true | xargs docker volume rm 2>/dev/null
	$(COMPOSE) build
	$(MAKE) up
	$(PYTHON) scripts/seed.py --seed $(SEED) --orders $(DEMO_ORDERS)
	@echo
	@echo "Gotowe. Pliki i profile Compose są w .env — make … i docker compose … działają bez export."
	@echo "Wyłączanie i włączanie: zamknij/otwórz Docker Desktop albo make stop / make start (docs/M3-M4-M5-demo.md)."
	@echo "Kolejność: M3 → M5 PITR → M4 S1 (≥ 15 min od startu) → M5 failover — docs/M3-M4-M5-demo.md"

demo-m5: export COMPOSE_FILE := docker-compose.yml
demo-m5: export COMPOSE_PROFILES := $(DEMO_M5_PROFILES)
demo-m5: ## M5 — failover i PITR (docs/M5-demo.md): USUWA wolumeny, stos standardowy z rpo-probe i AI, pełny seed
	$(call stack-env,demo-m5)
	$(COMPOSE) --profile '*' down -v --remove-orphans
	-docker volume ls -q --filter label=feniks.pitr=true | xargs docker volume rm 2>/dev/null
	$(COMPOSE) build
	$(MAKE) up
	$(PYTHON) scripts/seed.py --seed $(SEED)
	@echo
	@echo "Gotowe. Pliki i profile Compose są w .env — make … i docker compose … działają bez export."
	@echo "Przełączenie: make chaos S=S5, potem make failover REASON=\"AL-02 …\" — docs/M5-demo.md"

ai-collect: ## kampania przebiegów S1/S7 dla AI (US-39): make ai-collect [PLAN="S1 S7 …"]; potem eksport
	ai/lab/campaign.sh "$(PLAN)" ai/lab/runs
	$(MAKE) ai-export

ai-export: ## eksport zakończonych przebiegów z Prometheusa do dane.json (US-39)
	$(AI_RUN) python -m feniks_ai export --prometheus http://prometheus:9090 lab/runs

ai-train: ## trening i ewaluacja B0 i M1 (US-40, US-41): model do ai/model, dowody do evidence/US-41/<czas>
	mkdir -p evidence/US-41
	$(AI_RUN) python -m feniks_ai train lab/runs --model model \
	  --evidence /evidence/US-41/$${EVIDENCE:-$$(date -u +%Y-%m-%dT%H-%M-%SZ)}

ai-eval: ## końcowa ocena gotowego modelu na nowych przebiegach, bez treningu (US-52): dowody do evidence/US-52/<czas>
	mkdir -p evidence/US-52
	$(AI_RUN) python -m feniks_ai final lab/runs --model model \
	  --evidence /evidence/US-52/$${EVIDENCE:-$$(date -u +%Y-%m-%dT%H-%M-%SZ)}

ai-plot: ## wykresy ryzyka: make ai-plot EVIDENCE=<czas z evidence/US-41> (Python z ai/requirements-dev.txt)
	@[ -n "$(EVIDENCE)" ] || { echo "użycie: make ai-plot EVIDENCE=<katalog w evidence/US-41>" >&2; exit 2; }
	cd ai && $(PYTHON) -m feniks_ai plot --evidence ../evidence/US-41/$(EVIDENCE)
