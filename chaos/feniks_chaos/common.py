"""Wspólne kroki scenariuszy: stan replikacji i łącza, wykrywanie archiwizacji WAL i pgBackRest.

Archiwizację WAL i kopie pgBackRest wdraża US-22, a `restore_command` repliki — US-20. Scenariusze
nie zakładają ich istnienia: sprawdzają je w czasie działania i włączają zależne kroki tylko
wtedy (S7 — kopia pełna, S6 — informacja, czy PITR jest możliwy, S1 — błędy archiwizacji).
"""
from __future__ import annotations

import json
from collections.abc import Sequence

from .lab import LINK_PROXIES, Lab, Refused

STANZA = "feniks"
CHAOS_TOXIC_PREFIX = "chaos-"

REPLICATION_SQL = """
SELECT json_build_object(
  'lsn', pg_current_wal_lsn()::text,
  'slot', (SELECT json_build_object('istnieje', true, 'aktywny', active, 'wal_status', wal_status,
             'zatrzymany_wal_bajty', pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn))
           FROM pg_replication_slots WHERE slot_name = 'dr_slot'),
  'replikacja', (SELECT json_build_object('stan', state, 'klient', client_addr::text,
             'opoznienie_bajty', pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn),
             'odtworzone_lsn', replay_lsn::text)
           FROM pg_stat_replication WHERE application_name = 'db-replica' LIMIT 1),
  'ustawienia', (SELECT json_object_agg(name, setting || coalesce(unit, '')) FROM pg_settings
           WHERE name IN ('max_wal_size', 'min_wal_size', 'max_slot_wal_keep_size', 'wal_keep_size',
                          'archive_mode', 'archive_timeout', 'checkpoint_timeout', 'wal_segment_size'))
);
"""

REPLICA_SQL = """
SELECT json_build_object(
  'w_odtwarzaniu', pg_is_in_recovery(),
  'odebrane_lsn', pg_last_wal_receive_lsn()::text,
  'odtworzone_lsn', pg_last_wal_replay_lsn()::text,
  'ostatnia_odtworzona_transakcja', pg_last_xact_replay_timestamp(),
  'odbiornik', (SELECT status FROM pg_stat_wal_receiver)
);
"""

ARCHIVER_SQL = """
SELECT json_build_object('archive_mode', current_setting('archive_mode'),
  'zarchiwizowane', archived_count, 'bledy', failed_count,
  'ostatni_sukces', last_archived_time, 'ostatni_blad', last_failed_time)
FROM pg_stat_archiver;
"""


def replication_status(lab: Lab) -> dict:
    """Stan bazy głównej: LSN, slot dr_slot, połączenie repliki, ustawienia WAL."""
    return lab.psql_json(REPLICATION_SQL, timeout=30)


def replica_status(lab: Lab) -> dict | None:
    try:
        return lab.psql_json(REPLICA_SQL, service="db-replica", timeout=20)
    except Exception:  # noqa: BLE001 — replika niedostępna to też informacja
        return None


def pgbackrest_info(lab: Lab, service: str = "db-primary") -> dict:
    """Czy pgBackRest jest skonfigurowany: `pgbackrest info` dla stanzy `feniks` (US-22).

    Kody stanu stanzy: 0 — w porządku, 2 — brak kopii (stanza istnieje); inne — niegotowa.
    """
    res = lab.exec(service, "pgbackrest", f"--stanza={STANZA}", "--output=json", "info", user="postgres",
                   timeout=120, check=False)
    out = {"usluga": service, "kod_wyjscia": res.returncode, "gotowy": False, "kopie": 0}
    if res.returncode != 0:
        out["przyczyna"] = ((res.stderr or res.stdout).strip().splitlines() or ["brak wyjścia"])[-1][:200]
        return out
    try:
        stanzas = json.loads(res.stdout)
    except json.JSONDecodeError:
        out["przyczyna"] = "niepoprawny JSON z pgbackrest info"
        return out
    stanza = next((s for s in stanzas if s.get("name") == STANZA), None)
    if stanza is None:
        out["przyczyna"] = f"brak stanzy {STANZA}"
        return out
    code = (stanza.get("status") or {}).get("code")
    out.update({"status": code, "komunikat": (stanza.get("status") or {}).get("message"),
                "kopie": len(stanza.get("backup") or []), "gotowy": code in (0, 2)})
    return out


def backup_service(lab: Lab) -> str:
    """Kontener, z którego wykonujemy kopie: `backup-scheduler`, jeśli działa (US-22), inaczej
    `db-primary` (jak w PoC-2)."""
    return "backup-scheduler" if lab.running("backup-scheduler") else "db-primary"


def backup_status(lab: Lab) -> dict:
    """Archiwizacja WAL i kopie — od tego zależy, czy po S6 da się zrobić PITR (RB-02)."""
    arch = lab.psql_json(ARCHIVER_SQL, timeout=30)
    pgbr = pgbackrest_info(lab, backup_service(lab))
    archiving = arch.get("archive_mode") in ("on", "always")
    pitr = archiving and (arch.get("zarchiwizowane") or 0) > 0 and pgbr["gotowy"] and pgbr["kopie"] > 0
    return {"archiwizacja": arch, "pgbackrest": pgbr, "archiwizacja_wlaczona": archiving, "pitr_mozliwy": pitr}


def link_state(lab: Lab) -> dict:
    """Proxy vpn-link (zgodne z wan/vpn-link.json): włączone? jakie toksyny?"""
    proxies = lab.check_vpn_link()
    return {name: {"wlaczone": bool(proxies[name].get("enabled")),
                   "toksyny": [t.get("name") for t in proxies[name].get("toxics") or []]}
            for name in LINK_PROXIES}


def require_link_normal(lab: Lab) -> dict:
    """Łącze w stanie normalnym: oba proxy włączone, bez toksyn. Inaczej odmowa — inny test
    trwa albo poprzedni przebieg zostawił awarię (polecenie naprawy w komunikacie)."""
    state = link_state(lab)
    bad = [f"{n}: {'wyłączone' if not s['wlaczone'] else 'toksyny ' + ', '.join(s['toksyny'])}"
           for n, s in state.items() if not s["wlaczone"] or s["toksyny"]]
    if bad:
        raise Refused("łącze vpn-link nie jest w stanie normalnym (" + "; ".join(bad) + ") — "
                      "jeśli to pozostałość po przebiegu chaos: python3 chaos/chaos.py przywroc-lacze")
    return state


def restore_link(lab: Lab, proxies: Sequence[str] = LINK_PROXIES, *, all_toxics: bool = False) -> dict:
    """Włącza proxy i usuwa toksyny scenariuszy (`chaos-*`; z `all_toxics` — wszystkie)."""
    done: dict = {"wlaczone": [], "usuniete_toksyny": []}
    for name in proxies:
        for t in lab.toxics(name):
            tname = t.get("name", "")
            if all_toxics or tname.startswith(CHAOS_TOXIC_PREFIX):
                if lab.remove_toxic(name, tname):
                    done["usuniete_toksyny"].append(f"{name}/{tname}")
        lab.set_proxy_enabled(name, True)
        done["wlaczone"].append(name)
    return done


def require_replication(lab: Lab) -> dict:
    """Slot dr_slot istnieje i jest aktywny, replika odbiera WAL (streaming)."""
    st = replication_status(lab)
    if not st.get("slot"):
        raise Refused("brak slotu replikacji dr_slot (US-20: db/init/30-replication.sql — "
                      "wolumen bazy sprzed tej wersji? docker compose down -v)")
    repl = st.get("replikacja") or {}
    if not st["slot"].get("aktywny") or repl.get("stan") != "streaming":
        raise Refused(f"replika nie odbiera WAL (slot aktywny: {st['slot'].get('aktywny')}, "
                      f"stan: {repl.get('stan') or 'brak połączenia'}) — sprawdź db-replica i vpn-link")
    return st
