"""FR-08, US-36 — wiek kopii i wynik testu odtworzenia na dashboardzie D1 (metryki z pliku, bez środowiska).

Kryterium FR-08 (dokument 02): dashboard pokazuje aktywny ośrodek, opóźnienie replikacji, wiek kopii, wynik testu
odtworzenia i ryzyko AI. Łańcuch: backup-metrics.sh / verify_backup.py → wolumen backup-metrics → node-exporter-edge
(textfile collector) → Alloy → Prometheus → D1. Na żywo sprawdza go tests/monitoring/check-monitoring.sh i `make audit`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
D1 = json.loads((ROOT / "monitoring/grafana/dashboards/d1-ciaglosc-dzialania.json").read_text(encoding="utf-8"))
KOPIA = '{"archive":{"start":"0A","stop":"0B"},"label":"%s","lsn":{"start":"0/1","stop":"0/2"},' \
        '"timestamp":{"start":%d,"stop":%d},"type":"%s"}'


def metryki(tmp_path: Path, kopie: list[tuple[str, int, int, str]]) -> str:
    """Uruchamia backup-metrics.sh z atrapą pgbackrest, która zwraca podane kopie."""
    (tmp_path / "info.json").write_text('[{"backup":[' + ",".join(KOPIA % k for k in kopie) + '],"name":"feniks"}]')
    atrapa = tmp_path / "pgbackrest"
    atrapa.write_text(f'#!/bin/sh\ncat "{tmp_path}/info.json"\n')
    atrapa.chmod(0o755)
    subprocess.run([shutil.which("bash"), str(ROOT / "db/scripts/backup-metrics.sh")], check=True, timeout=30,
                   env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "FENIKS_METRICS_DIR": str(tmp_path)})
    return (tmp_path / "backup.prom").read_text()


def test_czas_ostatniej_kopii_kazdego_typu(tmp_path):
    wynik = metryki(tmp_path, [("20261226-010000F", 100, 110, "full"), ("20261227-010000F", 200, 215, "full"),
                               ("20261227-010000F_20261227-023000D", 300, 307, "diff")])
    assert 'feniks_backup_last_success_timestamp_seconds{type="full"} 215\n' in wynik
    assert 'feniks_backup_last_success_timestamp_seconds{type="diff"} 307\n' in wynik
    assert wynik.endswith("feniks_backup_count 3\n")


def test_puste_repozytorium_nie_udaje_kopii(tmp_path):
    wynik = metryki(tmp_path, [])
    assert "feniks_backup_last_success_timestamp_seconds{" not in wynik
    assert wynik.endswith("feniks_backup_count 0\n")


@pytest.mark.parametrize("metryka", [
    "haproxy_server_status",                          # aktywny ośrodek
    "pg_replication_lag_seconds",                     # opóźnienie replikacji
    "feniks_backup_last_success_timestamp_seconds",   # wiek kopii
    "feniks_restore_test_success",                    # wynik testu odtworzenia
    "feniks_failure_risk",                            # ryzyko AI
])
def test_d1_pokazuje_to_czego_wymaga_fr08(metryka):
    wyrazenia = [t.get("expr", "") for p in D1["panels"] for t in p.get("targets", [])]
    assert any(metryka in e for e in wyrazenia), f"D1 bez panelu z {metryka}"


def test_panele_d1_nie_nachodza_na_siebie():
    zajete: dict[tuple[int, int], str] = {}
    for p in D1["panels"]:
        g = p["gridPos"]
        for x in range(g["x"], g["x"] + g["w"]):
            for y in range(g["y"], g["y"] + g["h"]):
                assert (x, y) not in zajete, f"{p['title']} nachodzi na {zajete[x, y]}"
                zajete[x, y] = p["title"]
    assert len({p["id"] for p in D1["panels"]}) == len(D1["panels"])


def test_wspolny_wolumen_metryk():
    if shutil.which("docker") is None:
        pytest.skip("brak Docker CLI")
    polecenie = ["docker", "compose", "-f", "docker-compose.yml", "--profile", "*", "config", "--format", "json"]
    r = subprocess.run(polecenie, cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    if r.returncode != 0 and "is not a docker command" in r.stderr:
        pytest.skip("brak Docker Compose v2")
    uslugi = json.loads(r.stdout)["services"]
    zapis = {v["target"]: v for v in uslugi["backup-scheduler"]["volumes"]}["/var/lib/feniks-metrics"]
    odczyt = {v["target"]: v for v in uslugi["node-exporter-edge"]["volumes"]}["/textfile"]
    assert zapis["source"] == odczyt["source"] == "backup-metrics"
    assert odczyt.get("read_only") and not zapis.get("read_only")
    assert "--collector.textfile.directory=/textfile" in uslugi["node-exporter-edge"]["command"]
