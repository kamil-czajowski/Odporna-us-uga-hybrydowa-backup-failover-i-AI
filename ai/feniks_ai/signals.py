"""Sygnały modelu: zapytania PromQL do Prometheusa FENIKS (dok. 07, §3; dok. 08, §5).

Jedna definicja dla eksportu zbioru danych (US-39) i dla usługi ai-predictor (US-42) — cechy
w treningu i w działaniu liczone są z identycznych szeregów (krok 15 s, query_range).

Zmiany względem PoC-3 (nazwy metryk sprawdzone na działającym środowisku 11.12.2026):
- kod odpowiedzi aplikacji to etykieta `status` (nie `code`), bez ścieżki /metrics;
- `repl_backlog` zamiast `pg_replication_lag_seconds`: przy przerwie łącza replika nic nie odbiera,
  więc jej opóźnienie w sekundach wynosi 0 — rośnie zaległość slotu dr_slot w Edge (bajty WAL);
- `wal_free` dotyczy wolumenu /wal z nakładki S1 (chaos/compose.s1.yml);
- bez `req_rate` (liczba żądań): w przebiegach laboratoryjnych nie ma ruchu użytkowników, więc metryka
  liczy wyłącznie kontrole zdrowia (sondy blackbox, kontrole HAProxy, /metrics). Ich tempo zmieniało się
  w chwili odcięcia łącza i model z 11.12.2026 oparł się niemal wyłącznie na tym artefakcie (ważność
  permutacyjna). Wraca, gdy przebiegi dostaną ruch z loadgen (profil PERF-01);
- bez `pg_conn` (liczba połączeń z bazą) od 27.12.2026, usterka D-12: pula aplikacji sama zamyka połączenie
  nieużywane przez 10 min, a model z M4 brał ten spadek za zapowiedź awarii i w 2-godzinnym przebiegu bez
  awarii dawał fałszywe alarmy. Wyniki walidacji bez tego sygnału są takie same (dok. 08, §10.1).
"""

from __future__ import annotations

APP = 'site="edge",path!="/metrics"'

# id -> (PromQL, jednostka, opis). Kolejność = kolejność cech modelu (nie zmieniać bez nowej wersji).
METRICS: dict[str, tuple[str, str, str]] = {
    "probe_ok": ('avg_over_time(probe_success{job="blackbox",target="edge"}[15s])', "1",
                 "odsetek udanych sond Edge"),
    "probe_dur": ('avg_over_time(probe_duration_seconds{job="blackbox",target="edge"}[15s])', "s",
                  "czas sondy Edge"),
    "p95": (f"histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{{{APP}}}[1m])))",
            "s", "p95 czasu odpowiedzi"),
    "err_5xx": (f'(sum(rate(http_requests_total{{{APP},status=~"5.."}}[1m])) or vector(0))'
                f" / sum(rate(http_requests_total{{{APP}}}[1m]))", "1", "odsetek odpowiedzi 5xx"),
    "mem": ('max(process_resident_memory_bytes{job="app-primary"})', "B", "pamięć procesu aplikacji"),
    "cpu": ('max(rate(process_cpu_seconds_total{job="app-primary"}[1m]))', "rdzenie", "CPU procesu aplikacji"),
    "repl_backlog": ('max(pg_replication_slots_pg_wal_lsn_diff{site="edge",slot_name="dr_slot"})', "B",
                     "WAL zatrzymany przez slot repliki"),
    "arch_age": ('max(pg_stat_archiver_last_archive_age{site="edge"})', "s", "wiek ostatniej archiwizacji WAL"),
    "arch_fail": ('sum(increase(pg_stat_archiver_failed_count{site="edge"}[1m]))', "1",
                  "błędy archiwizacji w ostatniej minucie"),
    "wal_size": ('max(pg_wal_size_bytes{site="edge"})', "B", "rozmiar WAL"),
    "wal_free": ('max(node_filesystem_avail_bytes{site="edge",mountpoint="/wal"})', "B",
                 "wolne miejsce na wolumenie WAL"),
}
METRIC_IDS = list(METRICS)

# Sonda Edge co 5 s — do etykiet (T_fail: >= 3 kolejne nieudane sondy, dok. 07, §5).
PROBE_QUERY = 'probe_success{job="blackbox",target="edge"}'
