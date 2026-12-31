"""Blocarea automată numără și autentificările greșite din AI Hub și Dosare."""
import json
import os
import time
from datetime import datetime, timedelta

import pytest

from app import applogins, auth, ratelimit, security
from app.config import CONFIG

IP = "45.155.205.77"


def row(ip=IP, ok=False, detail="date greșite (din internet)", ago=1, action="login"):
    t = (datetime.now() - timedelta(minutes=ago)).isoformat(timespec="seconds")
    return json.dumps({"time": t, "user": "ion", "ip": ip, "action": action, "detail": detail, "ok": ok}, ensure_ascii=False)


@pytest.fixture
def apps(tmp_path, monkeypatch):
    logs = {}
    for n in ("AI Hub", "Dosare"):
        (tmp_path / n / "data").mkdir(parents=True)
        logs[n] = tmp_path / n / "data" / "audit.log"
    monkeypatch.setattr(applogins, "APPS", tuple((n, lambda n=n: str(tmp_path / n)) for n in logs))
    monkeypatch.setattr(security, "AB_FILE", tmp_path / "ab.json")
    monkeypatch.setattr(security, "ATTACK_FILE", tmp_path / "at.json")
    monkeypatch.setattr(security, "_ab_status", {"last_run": None, "last_error": None, "last_seen": {}, "sources": []})
    monkeypatch.setitem(CONFIG, "autoblock", {"enabled": True, "threshold": 5, "window_minutes": 15, "block_hours": 24, "whitelist": ["86.1.1.1"]})
    rules = []
    monkeypatch.setattr(security, "ps", lambda s, env=None, **k: rules.append(env["IP"]) if s == security._BLOCK else [])
    monkeypatch.setattr("app.alerts.on_block", lambda *a: None)
    auth._failures.clear(); ratelimit._probes.clear()

    def write(name, *rows):
        with open(logs[name], "a", encoding="utf-8") as f:
            f.write("".join(r + "\n" for r in rows))
    write.rules, write.logs = rules, logs
    yield write
    auth._failures.clear(); ratelimit._probes.clear()


def test_se_aduna_din_ambele_aplicatii(apps):
    apps("AI Hub", *[row()] * 3); apps("Dosare", row())
    security._ab_cycle()
    assert apps.rules == []
    w = security.ab_overview()["status"]
    assert w["watching"] == [{"ip": IP, "count": 4, "where": "AI Hub 3, Dosare 1"}]
    assert [x["name"] for x in w["sources"]] == ["Windows", "Server Manager", "AI Hub", "Dosare"]
    apps("Dosare", row(detail="cod 2FA greșit sau lipsă, după o parolă corectă (din internet)"))
    security._ab_cycle(); security._ab_cycle()
    assert apps.rules == [IP]                                                   # o singură dată
    assert security.ab_overview()["blocked"][0]["reason"] == "5 autentificări eșuate în 15 min (AI Hub 3, Dosare 2)"
    assert security.attack_stats()["reasons"] == [{"reason": "parole greșite", "count": 1}]


def test_se_aduna_cu_panoul(apps):
    auth._failures[IP] = [time.time()] * 2
    apps("AI Hub", *[row()] * 3)
    security._ab_cycle()
    assert apps.rules == [IP]


def test_ce_nu_se_numara(apps):
    apps("AI Hub", *[row(ago=20)] * 9)                                          # vechi
    apps("AI Hub", *[row(detail="cont blocat temporar")] * 9)                   # poate fi cineva cu parola corectă
    apps("AI Hub", *[row(action="schimbare parolă")] * 9, *[row(ago=-60)] * 9)
    apps("Dosare", *[row()] * 4, row(ok=True), *[row()] * 4)                    # reușita o ia de la zero
    security._ab_cycle()
    assert apps.rules == [] and security._ab_status["last_seen"] == {IP: {"Dosare": 4}}


def test_ip_uri_protejate_si_randuri_stricate(apps):
    apps("AI Hub", *[row(ip=x) for x in ("192.168.50.20", "127.0.0.1", "86.1.1.1", "?", "*", "0.0.0.0/0", "LocalSubnet") for _ in range(9)])
    apps("Dosare", "{", "[]", "7", "null", "[" * 100000, '{"action":"login"}', row(ip=None), row(ip=7), *[row()] * 5)
    security._ab_cycle()
    assert apps.rules == [IP]


def test_deblocat_de_mana_nu_e_blocat_la_loc(apps):
    apps("AI Hub", *[row()] * 6)
    security._ab_cycle()
    security.unblock(IP, by="audit", why="manual")
    security._ab_cycle()
    assert apps.rules == [IP] and security.ab_overview()["blocked"] == []
    st = security._state()
    st["history"][0]["time"] = (datetime.now() - timedelta(minutes=16)).isoformat(timespec="seconds")
    security._save_state(st)
    security._ab_cycle()
    assert apps.rules == [IP, IP]


def test_jurnal_mare_vechi_sau_necitibil(apps, monkeypatch):
    monkeypatch.setattr(applogins, "TAIL", 3000)
    apps("AI Hub", *[row(ip="45.155.205.1")] * 500, *[row()] * 5)
    assert applogins.read_log(apps.logs["AI Hub"], 15)[IP] == 5
    old = time.time() - 3600
    os.utime(apps.logs["AI Hub"], (old, old))
    assert applogins.read_log(apps.logs["AI Hub"], 15) == {}
    apps.logs["Dosare"].mkdir()                                                  # nu se poate citi: se vede, restul merge
    auth._failures[IP] = [time.time()] * 5
    security._ab_cycle()
    src = {x["name"]: x["error"] for x in security.ab_overview()["status"]["sources"]}
    assert apps.rules == [IP] and src["AI Hub"] is None and src["Dosare"]


def test_oprita_sau_fara_aplicatii(apps, monkeypatch):
    apps("AI Hub", *[row()] * 9)
    CONFIG["autoblock"]["enabled"] = False
    security._ab_cycle()
    assert apps.rules == []
    CONFIG["autoblock"]["enabled"] = True
    monkeypatch.setattr(applogins, "APPS", (("AI Hub", lambda: None),))
    security._ab_cycle()
    assert apps.rules == [] and len(security._ab_status["sources"]) == 2
