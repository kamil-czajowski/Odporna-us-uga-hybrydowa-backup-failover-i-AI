# Próba generalna M3 + M4 + M5 na jednym stosie — 12.12.2026

Stos: `make demo` (nakładka S1, profile `core,monitoring,ai,test`, 5000 zamówień). Kolejność i polecenia:
[docs/M3-M4-M5-demo.md](../../../docs/M3-M4-M5-demo.md), rozdział 8 (tabela czasów).

| Plik | Zawartość |
|---|---|
| `chaos/*-S6/`, `chaos/*-S1/` | logi wstrzyknięć S6 (xid 866) i S1 (odcięcie łącza 13:43:01, PANIC 13:48:38) |
| `chaos/s1-konsola.txt` | wyjście `make chaos S=S1` |
| `rb02-pitr/` | RB-02 `make restore XID=866` na nakładce S1 (WAL odtworzonej bazy na tmpfs) |
| `rb01-failover-po-S1/` | RB-01 `make failover` po AL-02 — 4,4 s |
| `probe.jsonl` | wszystkie zapisy kontrolne `rpo-probe` (EDGE → BRAK przy PITR → EDGE → BRAK po PANIC → DR) |
| `alerts.json`, `ryzyko-ai.json` | alerty z Prometheusa i ryzyko AI z ostatnich 30 min |

Wnioski: AL-11 3 min 50 s przed awarią; failover 4,4 s; przerwa dla klienta po PANIC ok. 44 s; RPO po S1 5 min 37 s
(340 zapisów kontrolnych z okresu odcięcia łącza) — ostrzeżenie AI ma sens właśnie dlatego; SEC-09 zaliczony.
