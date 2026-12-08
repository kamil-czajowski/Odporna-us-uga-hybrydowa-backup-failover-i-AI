"""Szkielet przebiegu i wiersz poleceń: sprzątanie przy przerwaniu i błędzie, kody wyjścia,
plan z ziarna bez dotykania środowiska, wycofanie toksyn S7, sterowanie tempem S1."""
from __future__ import annotations

import json
import types

import pytest
from feniks_chaos import cli, s1, s5, s7
from feniks_chaos.injlog import validate_file
from feniks_chaos.lab import Refused
from feniks_chaos.runner import RunContext

T0 = 1796765400.0


# ------------------------------------------------------------------ RunContext


def test_run_context_directory_and_unique_run_id(tmp_path, monkeypatch):
    monkeypatch.setattr("feniks_chaos.runner.time.time", lambda: T0)
    a = RunContext("S1", 1, tmp_path, quiet=True)
    b = RunContext("S1", 1, tmp_path, quiet=True)
    assert a.run_id == "2026-12-08T21-30-00Z-S1" and b.run_id == "2026-12-08T21-30-00Z-S1-2"
    assert a.dir.is_dir() and a.log.path == a.dir / "wstrzykniecia.jsonl"


def test_cleanups_run_in_reverse_skip_disarmed_and_survive_errors(tmp_path):
    ctx = RunContext("S7", 1, tmp_path, quiet=True)
    done = []
    ctx.on_cleanup("pierwsze", lambda: done.append(1))
    ctx.on_cleanup("rozbrojone", lambda: done.append(2)).disarm()

    def broken():
        raise RuntimeError("API nie odpowiada")

    ctx.on_cleanup("zepsute", broken)
    ctx.on_cleanup("ostatnie", lambda: done.append(4))
    errors = ctx.run_cleanups()
    assert done == [4, 1]
    assert errors == ["zepsute: API nie odpowiada"]
    assert ctx.run_cleanups() == []            # stos pusty — drugi raz nic się nie dzieje


def test_sleep_until_stops_early_on_check(tmp_path):
    ctx = RunContext("S1", 1, tmp_path, quiet=True)
    assert ctx.sleep_until(ctx.elapsed() + 30, check=lambda: True) is True
    assert ctx.sleep_until(-1) is False


# ------------------------------------------------------------------ CLI: plan bez środowiska


def test_plan_only_is_deterministic(capsys):
    args = ["S7", "--seed", "27", "--tylko-plan", "--czas-s", "240", "--liczba", "3"]
    assert cli.main(args) == 0
    first = capsys.readouterr().out
    assert cli.main(args) == 0
    assert capsys.readouterr().out == first
    data = json.loads(first)
    assert data["ziarno"] == 27 and [e["rodzaj"] for e in data["plan"]["zdarzenia"]] == [
        "drgania_lacza", "pik_zapisu", "kopia_pelna"]


def test_plan_only_lowercase_alias_and_option_errors(capsys):
    assert cli.main(["s1", "--seed", "7", "--tylko-plan"]) == 0
    assert json.loads(capsys.readouterr().out)["plan"]["degradacja_s"] == 438.307
    assert cli.main(["S6", "--seed", "1", "--tylko-plan", "--nadpisanie", "0.6", "0.6",
                     "--usuniecie", "0.4", "0.4"]) == 2
    with pytest.raises(SystemExit) as e:
        cli.main(["S1", "--seed", "-1", "--tylko-plan"])
    assert e.value.code == 2


def test_validate_command(tmp_path, capsys):
    ctx = RunContext("S5", 3, tmp_path, quiet=True)
    ctx.log.event("start", "start")
    assert cli.main(["waliduj", str(ctx.log.path)]) == 1          # bez zdarzenia koniec
    ctx.log.event("koniec", "koniec", wynik="awaria")
    assert cli.main(["waliduj", str(ctx.log.path)]) == 0
    assert "OK" in capsys.readouterr().out


# ------------------------------------------------------------------ CLI: przebieg z udawanym scenariuszem


def fake_scenario(monkeypatch, execute):
    module = types.SimpleNamespace(add_arguments=s5.add_arguments, make_plan=s5.make_plan, execute=execute)
    monkeypatch.setitem(cli.SCENARIOS, "S5", module)
    monkeypatch.setattr(cli, "Lab", lambda: object())


def run_fake(tmp_path):
    code = cli.main(["S5", "--seed", "5", "--katalog", str(tmp_path), "--cicho"])
    (run_dir,) = list(tmp_path.iterdir())
    events, errors = validate_file(run_dir / "wstrzykniecia.jsonl")
    assert errors == []
    return code, events


def test_run_success_logs_start_and_end(tmp_path, monkeypatch):
    def execute(ctx, lab, plan, args):
        ctx.log.event("wstrzykniecie", "docker_kill", cele=["feniks-db-primary-1"])
        return {"wynik": "awaria", "kod": 0, "opis": "ok", "parametry": {"przywracanie": ["polecenie"]}}

    fake_scenario(monkeypatch, execute)
    monkeypatch.setenv("FENIKS_OPERATOR", "Cloud/DevOps")
    code, events = run_fake(tmp_path)
    assert code == 0
    assert [e["zdarzenie"] for e in events] == ["start", "wstrzykniecie", "koniec"]
    start = events[0]["parametry"]
    assert start["operator"] == "Cloud/DevOps" and start["plan"]["sygnal"] == "KILL"
    assert events[-1]["wynik"] == "awaria" and events[-1]["parametry"]["bledy_sprzatania"] == []


@pytest.mark.parametrize("error", [KeyError("getpwuid(): uid not found: 1000"), OSError("brak użytkownika")])
def test_operator_unknown_when_system_user_cannot_be_read(tmp_path, monkeypatch, error):
    # kontener z UID bez wpisu w /etc/passwd: getpass.getuser() zgłasza KeyError (3.12) albo OSError (3.13)
    def execute(ctx, lab, plan, args):
        return {"wynik": "awaria", "kod": 0, "opis": "ok", "parametry": {}}

    def getuser():
        raise error

    fake_scenario(monkeypatch, execute)
    monkeypatch.delenv("FENIKS_OPERATOR", raising=False)
    monkeypatch.setattr(cli.getpass, "getuser", getuser)
    code, events = run_fake(tmp_path)
    assert code == 0 and events[0]["parametry"]["operator"] == "nieznany"


def test_refusal_changes_nothing_and_exits_2(tmp_path, monkeypatch):
    def execute(ctx, lab, plan, args):
        raise Refused("brak kontenera feniks-db-primary-1")

    fake_scenario(monkeypatch, execute)
    code, events = run_fake(tmp_path)
    assert code == 2 and events[-1]["wynik"] == "odmowa"
    assert "brak kontenera" in events[-1]["parametry"]["przyczyna"]


def test_interrupt_runs_cleanups_and_exits_130(tmp_path, monkeypatch):
    undone = []

    def execute(ctx, lab, plan, args):
        ctx.on_cleanup("lacze", lambda: undone.append("lacze"))
        ctx.on_cleanup("toksyna", lambda: undone.append("toksyna"))
        raise KeyboardInterrupt

    fake_scenario(monkeypatch, execute)
    code, events = run_fake(tmp_path)
    assert code == 130 and undone == ["toksyna", "lacze"]
    assert events[-1]["wynik"] == "przerwane"


def test_unexpected_error_is_logged_and_cleaned_up(tmp_path, monkeypatch):
    undone = []

    def execute(ctx, lab, plan, args):
        ctx.on_cleanup("generator", lambda: undone.append("generator"))
        raise ZeroDivisionError("ups")

    fake_scenario(monkeypatch, execute)
    code, events = run_fake(tmp_path)
    assert code == 1 and undone == ["generator"]
    assert [e["zdarzenie"] for e in events][-2:] == ["blad", "koniec"]
    assert events[-2]["parametry"]["typ"] == "ZeroDivisionError"


def test_failed_cleanup_turns_success_into_error(tmp_path, monkeypatch):
    def execute(ctx, lab, plan, args):
        def broken():
            raise RuntimeError("toksyna została")
        ctx.on_cleanup("toksyna", broken)
        return {"wynik": "ok", "kod": 0, "opis": "ok"}

    fake_scenario(monkeypatch, execute)
    code, events = run_fake(tmp_path)
    assert code == 1
    assert events[-1]["parametry"]["bledy_sprzatania"] == ["toksyna: toksyna została"]


# ------------------------------------------------------------------ S7: toksyny wycofane także po przerwaniu


class ToxicLab:
    def __init__(self):
        self.active = set()

    def name(self, service):
        return f"feniks-{service}-1"

    def add_toxic(self, proxy, toxic):
        self.active.add((proxy, toxic["name"]))
        return toxic

    def remove_toxic(self, proxy, name):
        if (proxy, name) in self.active:
            self.active.remove((proxy, name))
            return True
        return False


LINK_EVENT = {"nr": 1, "rodzaj": "drgania_lacza", "start_s": 0.0, "czas_s": 0.01,
              "parametry": {"proxy": "oba", "opoznienie_ms": 100, "rozrzut_ms": 20}}


def test_s7_link_toxics_self_remove(tmp_path):
    ctx = RunContext("S7", 1, tmp_path, quiet=True)
    lab = ToxicLab()
    s7._link(ctx, lab, LINK_EVENT)
    assert lab.active == set()
    kinds = [(e["zdarzenie"], e["krok"]) for e in ctx.log.events]
    assert kinds == [("wstrzykniecie", "s7_1_drgania_lacza"), ("wycofanie", "s7_1_drgania_lacza")]
    assert len(ctx.log.events[0]["parametry"]["toksyny"]) == 4    # 2 proxy × 2 kierunki
    assert ctx.run_cleanups() == []                                # nic nie zostało uzbrojone


def test_s7_link_toxics_removed_on_interrupt(tmp_path, monkeypatch):
    ctx = RunContext("S7", 1, tmp_path, quiet=True)
    lab = ToxicLab()

    def interrupted(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(s7.time, "sleep", interrupted)
    with pytest.raises(KeyboardInterrupt):
        s7._link(ctx, lab, LINK_EVENT)
    assert len(lab.active) == 4
    assert ctx.run_cleanups() == []
    assert lab.active == set()


# ------------------------------------------------------------------ S1: sterowanie tempem


def test_s1_rate_controller_recomputes_every_step_after_cut():
    mib = 1024 * 1024
    plan = {"degradacja_s": 300.0, "ruch": [{"od_s": 0.0, "mnoznik": 1.0}, {"od_s": 100.0, "mnoznik": 0.5},
                                           {"od_s": 200.0, "mnoznik": 1.5}]}
    capacity = {"value": 120.0 * mib}
    ctl = s1.RateController(plan, T0, 1000.0, lambda: capacity["value"], recompute=True)
    assert ctl.rate(T0 + 10) == 1000.0                  # przed odcięciem: tempo bazowe z planu
    ctl.cut(T0 + 60)
    assert ctl.rate(T0 + 61) == pytest.approx(120 * mib / 299)       # pojemność / pozostały czas
    assert ctl.rate(T0 + 70) == pytest.approx(120 * mib / 290)       # przeliczane w każdym kroku
    capacity["value"] = 30.0 * mib
    assert ctl.rate(T0 + 150) == pytest.approx(0.5 * 30 * mib / 210)
    capacity["value"] = 0.0                              # koniec: co najmniej segment na 15 s
    assert ctl.rate(T0 + 355) == pytest.approx(1.5 * 16 * mib / 15)
    assert ctl.rate(T0 + 500) == pytest.approx(1.5 * 16 * mib / 15)
    capacity["value"] = None                             # brak próbki — tempo bez zmian
    assert ctl.rate(T0 + 501) == pytest.approx(1.5 * 16 * mib / 15)
    assert [h["mnoznik"] for h in ctl.history] == [1.0, 1.0, 0.5, 1.5]


def test_s1_rate_controller_fixed_rate_for_dr04():
    plan = {"degradacja_s": 300.0, "ruch": [{"od_s": 0.0, "mnoznik": 1.2}]}
    ctl = s1.RateController(plan, T0, 1000.0, lambda: 1.0, recompute=False)
    ctl.cut(T0 + 5)
    assert ctl.rate(T0 + 6) == pytest.approx(1200.0)
