#!/usr/bin/env bash
# Statyczna kontrola monitoringu (US-34–US-37): konfiguracja Prometheusa, reguły alertów i ich testy
# jednostkowe (promtool, ten sam obraz co w docker-compose.yml) oraz poprawność dashboardów Grafany.
# Nie wymaga uruchomionego stosu. Użycie: tests/monitoring/check-monitoring.sh
set -euo pipefail
cd "$(dirname "$0")/../.."

IMG=$(sed -n 's/^ *image: \(prom\/prometheus:.*\)$/\1/p' docker-compose.yml | head -1)
[ -n "$IMG" ] || { echo "nie znaleziono obrazu prom/prometheus w docker-compose.yml" >&2; exit 2; }
promtool() { docker run --rm --entrypoint promtool -v "$PWD/monitoring/prometheus:/etc/prometheus:ro" -w /etc/prometheus "$IMG" "$@"; }

ok=0; fail=0
step() { local name=$1; shift; if "$@"; then echo "PASS  $name"; ok=$((ok+1)); else echo "FAIL  $name"; fail=$((fail+1)); fi; }

# check config sprawdza też pliki reguł (rule_files) — ale nie pliki CA ze ścieżek sekretów
step "promtool check config"   promtool check config --syntax-only prometheus.yml
step "promtool check rules"    sh -c 'for f in monitoring/prometheus/rules/*.yml; do docker run --rm --entrypoint promtool -v "$PWD/monitoring/prometheus:/etc/prometheus:ro" '"$IMG"' check rules "/etc/prometheus/rules/$(basename "$f")" || exit 1; done'
step "promtool test rules"     sh -c 'docker run --rm --entrypoint promtool -v "$PWD/monitoring/prometheus:/p:ro" -w /p/tests '"$IMG"' test rules rules_test.yml'
step "dashboardy: poprawny JSON, uid, źródło danych" python3 - <<'PY'
import json, pathlib, sys
bad = 0
for p in sorted(pathlib.Path("monitoring/grafana/dashboards").glob("*.json")):
    d = json.loads(p.read_text())
    uids = {t["datasource"]["uid"] for pan in d["panels"] for t in pan.get("targets", [])}
    if not d.get("uid") or uids - {"prometheus"}:
        print(f"  {p}: uid={d.get('uid')} źródła={uids}", file=sys.stderr); bad += 1
    print(f"  {p.name}: {d['title']}, paneli {sum(pan['type'] != 'row' for pan in d['panels'])}")
sys.exit(bad)
PY
# każdy alert Must z ADR-012 ma regułę z etykietą alert_id
step "reguły Must: AL-01, 02, 04, 07, 11, 12, 13" sh -c 'for a in AL-01 AL-02 AL-04 AL-07 AL-11 AL-12 AL-13; do grep -q "alert_id: $a" monitoring/prometheus/rules/*.yml || { echo "  brak $a" >&2; exit 1; }; done'

# ryzyko AI dotyczy Edge: etykieta site z metryki musi przetrwać scrape (inaczej AL-11 i D1 nie widzą danych)
step "ai-predictor: honor_labels (site=\"edge\" z metryki)" sh -c 'grep -A6 "job_name: ai-predictor" monitoring/prometheus/prometheus.yml | grep -q "honor_labels: true"'

echo "Wynik: $ok PASS, $fail FAIL"
[ "$fail" -eq 0 ]
