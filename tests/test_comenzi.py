"""Comenzile din panou: doar cele din listă, fără text liber de la browser."""
import subprocess
import sys

import pytest

from app import commands


def test_doar_din_lista(login, monkeypatch):
    rulate = []
    monkeypatch.setattr(commands, "IS_WINDOWS", True)
    monkeypatch.setattr(commands.subprocess, "run", lambda a, **k: rulate.append(a) or subprocess.CompletedProcess(a, 0, b"ok", None))
    assert login.post("/api/commands/run", json={"id": "plan"}, headers={"X-SM-Request": "0"}).status_code == 403
    for d in ({"id": "powercfg /list"}, {"id": ""}, {"cmd": "whoami"}, {"id": "ping"}, *({"id": "ping", "target": t} for t in ("-t", "/?", "a b", "a&calc", "a|b", "a\nb", "$(x)", "..", "a" * 300))):
        assert login.post("/api/commands/run", json=d).status_code == 400
    assert not rulate


def test_argumente(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    argv, shown = commands._argv("ping", " www.esurvey.ro ")
    assert argv[1:] == ["-n", "4", "www.esurvey.ro"] and argv[0].endswith("ping.exe") and argv[0].startswith(r"C:\Windows") and shown == "ping -n 4 www.esurvey.ro"
    assert commands._argv("nslookup", "2a02:2f00::1")[0][1] == "2a02:2f00::1"
    assert commands._argv("plan", "; altceva")[0][1:] == ["/getactivescheme"]           # adresa se ignoră unde nu e cerută
    for _g, c, _a, sec in commands.LIST.values():
        assert not set(c) & set("&|<>^%\"'") and sec <= 180


def test_autentificare(login):
    assert login.get("/api/commands").json()[0]["cmd"] == "powercfg /getactivescheme"
    login.cookies.clear()
    assert login.get("/api/commands").status_code == 401 and login.post("/api/commands/run", json={"id": "plan"}).status_code == 401


@pytest.mark.skipif(sys.platform != "win32", reason="comenzi Windows")
def test_pe_windows():
    """Toate comenzile pornesc cu adevărat; cele care depind de calculator pot întoarce alt cod."""
    for cid in commands.LIST:
        if cid in ("gpu", "gpu_detalii", "tracert", "imagine"):
            continue
        r = commands.run(cid, "localhost")
        assert r["out"], cid
        if cid not in ("sesiuni", "umbre", "fisiere", "ora", "ping", "nslookup"):
            assert r["code"] == 0, (cid, r)
    assert "GUID" in commands.run("plan")["out"]
