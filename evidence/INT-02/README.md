# INT-02 — środowisko na czystej maszynie

Każdy przebieg zaczyna od świeżego klona i pustego Dockera w kontenerze (`make test-int02`). Laptop z Apple Silicon.

| Przebieg (UTC) | Obrazy | Wynik | Czas | Uwagi |
|---|---|---|---|---|
| [`2026-12-27T17-36-11Z`](2026-12-27T17-36-11Z/report.json) | arm64 | **zaliczony** | 2 min 16 s | **wynik końcowy**; usługi sprawdzone po starcie i na końcu |
| [`2026-12-27T17-39-00Z`](2026-12-27T17-39-00Z/report.json) | amd64 w emulacji | **zaliczony** | 2 min 52 s | jw., Grafana z limitem pamięci 1 GiB; czas w emulacji nie jest miarą NFR-07 |
| [`2026-12-27T17-30-41Z`](2026-12-27T17-30-41Z/report.json) | amd64 w emulacji | „zaliczony”, ale **błędnie** | 2 min 55 s | Grafana została zatrzymana już po kontroli usług i test tego nie zauważył (D-19) |
| [`2026-12-27T17-27-56Z`](2026-12-27T17-27-56Z/report.json) | amd64 w emulacji | niezaliczony | — | Grafana przekroczyła limit pamięci jeszcze przed kontrolą usług |
| [`2026-12-27T17-25-08Z`](2026-12-27T17-25-08Z/report.json) | arm64 | zaliczony | 2 min 14 s | przed poprawką D-19 |
| [`2026-12-27T11-53-56Z`](2026-12-27T11-53-56Z/report.json) | arm64 | zaliczony | 2 min 15 s | pierwszy przebieg |

**Dlaczego Grafana nie mieści się w limicie tylko w emulacji.** Emulator trzyma przetłumaczony kod w pamięci kontenera.
Grafana potrzebowała wtedy 770–930 MiB, a na zwykłych obrazach ok. 320 MiB, przy limicie 512 MiB. Prawdziwy procesor x86_64
nie potrzebuje emulacji, dlatego limitu w `docker-compose.yml` nie zmieniliśmy. Na takim komputerze nikt jeszcze testu nie
uruchomił.
