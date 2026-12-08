"""Bezpieczeństwo dostępu do laboratorium: etykiety kontenerów, API Toxiproxy tylko na 127.0.0.1,
proxy zgodne z wan/vpn-link.json, wywołania po identyfikatorze kontenera, SQL przez stdin."""
from __future__ import annotations

import json
import subprocess

import pytest
from feniks_chaos import common
from feniks_chaos.lab import ROOT, Lab, Refused, check_labels, compose_command, expected_proxies

LABELS = {"com.docker.compose.project": "feniks", "com.docker.compose.service": "db-primary", "feniks.lab": "true"}


def container(service="db-primary", *, running=True, labels=None, cid="c0ffee"):
    lab_labels = dict(LABELS, **{"com.docker.compose.service": service})
    return {"Id": cid, "Config": {"Labels": labels if labels is not None else lab_labels},
            "State": {"Running": running, "Status": "running" if running else "exited"}}


class FakeDocker:
    """Zastępuje `run`: odpowiada na `docker inspect`, zapisuje pozostałe polecenia."""

    def __init__(self, containers):
        self.containers = containers
        self.calls = []

    def __call__(self, cmd, *, input=None, timeout=60.0, check=True, env=None):
        self.calls.append({"cmd": list(cmd), "input": input})
        if cmd[:2] == ["docker", "inspect"]:
            info = self.containers.get(cmd[-1].removeprefix("feniks-").removesuffix("-1"))
            if info is None:
                return subprocess.CompletedProcess(cmd, 1, "", "Error: No such object")
            return subprocess.CompletedProcess(cmd, 0, json.dumps([info]), "")
        return subprocess.CompletedProcess(cmd, 0, "wynik\n", "")


# ------------------------------------------------------------------ etykiety i kontenery


def test_check_labels():
    assert check_labels(container(), "feniks", "db-primary") == []
    problems = check_labels(container(labels={"com.docker.compose.project": "inny"}), "feniks", "db-primary")
    assert len(problems) == 3
    assert check_labels({}, "feniks", "db-primary")


@pytest.mark.parametrize("api", ["http://0.0.0.0:8475", "http://localhost:8475", "https://127.0.0.1:8475",
                                 "http://10.207.13.10:8474"])
def test_toxiproxy_api_only_on_loopback(api):
    with pytest.raises(Refused):
        Lab(api=api)


def test_require_accepts_lab_container_and_uses_its_id():
    docker = FakeDocker({"db-primary": container(cid="abc123")})
    lab = Lab(runner=docker)
    assert lab.require("db-primary") == "abc123"
    lab.exec("db-primary", "sh", "-c", "true", user="postgres", env={"WAL": "/pgwal"})
    cmd = docker.calls[-1]["cmd"]
    assert cmd == ["docker", "exec", "-u", "postgres", "-e", "WAL=/pgwal", "abc123", "sh", "-c", "true"]


@pytest.mark.parametrize("info, fragment", [
    (None, "brak kontenera"),
    (container(labels={**LABELS, "feniks.lab": "false"}), "nie należy do laboratorium"),
    (container(labels={**LABELS, "com.docker.compose.project": "obcy"}), "nie należy do laboratorium"),
    (container(running=False), "nie działa"),
])
def test_require_refuses_foreign_or_stopped_container(info, fragment):
    lab = Lab(runner=FakeDocker({"db-primary": info} if info else {}))
    with pytest.raises(Refused, match=fragment):
        lab.require("db-primary")


def test_psql_sends_sql_on_stdin_as_postgres():
    docker = FakeDocker({"db-primary": container(cid="abc123")})
    lab = Lab(runner=docker)
    lab.psql("SELECT 'tajne';", db="orders", variables={"sol": 7}, app="test")
    call = docker.calls[-1]
    assert call["input"] == "SELECT 'tajne';"
    assert "SELECT 'tajne';" not in " ".join(call["cmd"])
    assert call["cmd"][:8] == ["docker", "exec", "-i", "-u", "postgres", "-e", "PGAPPNAME=test", "abc123"]
    assert ["-v", "ON_ERROR_STOP=1"] == call["cmd"][call["cmd"].index("ON_ERROR_STOP=1") - 1:][:2]
    assert "sol=7" in call["cmd"]


def test_kill_uses_verified_ids():
    docker = FakeDocker({"db-primary": container(cid="id-db"),
                         "app-primary": container("app-primary", cid="id-app")})
    lab = Lab(runner=docker)
    lab.kill(["app-primary", "db-primary"])
    assert docker.calls[-1]["cmd"] == ["docker", "kill", "--signal", "KILL", "id-app", "id-db"]


# ------------------------------------------------------------------ vpn-link


def test_expected_proxies_from_repository_config():
    proxies = expected_proxies()
    assert set(proxies) == {"edge-pg", "dr-s3"}
    assert proxies["edge-pg"] == ("10.207.6.10:15432", "db-primary:5432")


def api_state(enabled=True, toxics=()):
    exp = expected_proxies()
    return {name: {"name": name, "listen": listen, "upstream": up, "enabled": enabled,
                   "toxics": [{"name": t} for t in toxics]} for name, (listen, up) in exp.items()}


def test_check_vpn_link_accepts_matching_and_refuses_other_proxies(monkeypatch):
    lab = Lab(runner=FakeDocker({"vpn-link": container("vpn-link")}))
    monkeypatch.setattr(lab, "proxies", lambda: api_state())
    assert set(lab.check_vpn_link()) == {"edge-pg", "dr-s3"}
    other = api_state()
    other["edge-pg"]["upstream"] = "gdzies-indziej:5432"
    monkeypatch.setattr(lab, "proxies", lambda: other)
    with pytest.raises(Refused, match="niezgodne z wan/vpn-link.json"):
        lab.check_vpn_link()


def test_check_vpn_link_refuses_when_api_down(monkeypatch):
    lab = Lab(runner=FakeDocker({"vpn-link": container("vpn-link")}))

    def down():
        raise OSError("Connection refused")

    monkeypatch.setattr(lab, "proxies", down)
    with pytest.raises(Refused, match="nie odpowiada"):
        lab.check_vpn_link()


class FakeLink:
    def __init__(self, enabled=True, toxics=()):
        self.state = api_state(enabled, toxics)
        self.removed, self.enabled = [], []

    def check_vpn_link(self):
        return self.state

    def toxics(self, proxy):
        return self.state[proxy]["toxics"]

    def remove_toxic(self, proxy, name):
        self.removed.append(f"{proxy}/{name}")
        return True

    def set_proxy_enabled(self, proxy, enabled):
        self.enabled.append((proxy, enabled))


def test_require_link_normal():
    assert common.require_link_normal(FakeLink())["edge-pg"]["wlaczone"] is True
    with pytest.raises(Refused, match="przywroc-lacze"):
        common.require_link_normal(FakeLink(enabled=False))
    with pytest.raises(Refused, match="toksyny"):
        common.require_link_normal(FakeLink(toxics=["chaos-s7-1-upstream"]))


def test_restore_link_removes_only_chaos_toxics_unless_asked():
    link = FakeLink(toxics=["chaos-s7-1-upstream", "us18-opoznienie"])
    done = common.restore_link(link)
    assert sorted(done["usuniete_toksyny"]) == ["dr-s3/chaos-s7-1-upstream", "edge-pg/chaos-s7-1-upstream"]
    assert sorted(done["wlaczone"]) == ["dr-s3", "edge-pg"]
    assert all(enabled for _, enabled in link.enabled)
    everything = FakeLink(toxics=["chaos-x", "us18-opoznienie"])
    assert len(common.restore_link(everything, all_toxics=True)["usuniete_toksyny"]) == 4


# ------------------------------------------------------------------ polecenia przywracania


def with_files(*files):
    return {"Config": {"Labels": {"com.docker.compose.project.config_files": ",".join(files)}}}


def test_compose_command_follows_files_used_by_compose(tmp_path):
    assert compose_command(None) == "docker compose"
    assert compose_command(with_files(str(ROOT / "docker-compose.yml"))) == "docker compose"
    assert (compose_command(with_files(str(ROOT / "docker-compose.yml"), str(ROOT / "chaos" / "compose.s1.yml")))
            == "docker compose -f docker-compose.yml -f chaos/compose.s1.yml")
    # pliki spoza repozytorium: sama nazwa — bez ścieżek z komputera operatora w logu
    outside = tmp_path / "prywatny" / "nakladka.yml"
    assert compose_command(with_files(str(ROOT / "docker-compose.yml"), str(outside))) == \
        "docker compose -f docker-compose.yml -f nakladka.yml"
