"""Pregătirea serverului pentru managerul ARK: ce se verifică, ce se descarcă și de unde, ce se creează."""
import hashlib
import json
import ssl
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import ark, arksetup as a, winops


@pytest.fixture
def lume(tmp_path, monkeypatch):
    d = tmp_path / "ESRV ARK" / "Manager"
    (d / "src").mkdir(parents=True)
    (d / "data").mkdir()
    for f in ("src/index.js", "package.json", "service.bat"):
        (d / f).write_text("x")
    game = tmp_path / "srv" / "island"
    exe = game / "ShooterGame" / "Binaries" / "Win64" / "ArkAscendedServer.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("x")
    cfg = {"panel": {"port": 3737}, "steamcmdDir": str(tmp_path / "steam"), "servers": [
        {"id": "a1", "name": "The Island", "port": 7801, "installDir": str(game), "adminPassword": "SECRET-ADMIN", "schedule": {"autoStart": True}},
        {"id": "b2", "name": "Ragnarok", "port": 7807, "installDir": str(tmp_path / "nu"), "schedule": {}}]}
    (d / "data" / "config.json").write_text(json.dumps(cfg))
    monkeypatch.setattr(ark, "find_dir", lambda: str(d))
    monkeypatch.setattr(a, "WORK", tmp_path / "work")
    monkeypatch.setattr(a, "SYS32", tmp_path / "sys32")
    monkeypatch.setattr(a, "node", lambda: (r"C:\Program Files\nodejs", "v26.15.1"))
    monkeypatch.setattr(a, "listening", lambda p: False)
    a._cache["v"] = None
    a._state.update(running=False, step="", log=[], error=None, done=False)

    class L:
        dir, conf, win, calls = d, cfg, {"open": [], "task": None, "rules": [], "cert": False}, []

    def ps(script, args=None, timeout=60):
        L.calls.append((script, args or {}))
        return dict(L.win) if script == a._CHECK else None

    monkeypatch.setattr(winops, "ps", ps)
    return L


def ids(c, ok):
    return {i["id"] for i in c["items"] if i["ok"] is ok}


def test_dupa_reinstalare(lume):
    c = a.check(True)
    assert ids(c, False) == {"vc14", "vc12", "directx", "cert", "task"} and not c["ready"]
    assert [x["port"] for x in c["closed"]] == [7801, 7807] and c["missing"] == ["Ragnarok"] and c["auto"] == ["The Island"]
    assert "SECRET" not in json.dumps(c)                             # nicio parolă din config nu ajunge în pagină


def test_tot_in_regula(lume, tmp_path):
    a.SYS32.mkdir()
    for fs in a.FILES.values():
        for f in fs:
            (a.SYS32 / f).write_text("x")
    lume.win.update(cert=True, rules=[{"name": "ArkManager-a1", "port": "7801", "proto": "UDP"}, {"name": "ArkManager-b2", "port": "7800", "proto": "UDP"}],
                    task={"state": "Ready", "boot": True, "args": f'/c ""{lume.dir}\\service.bat" "C:\\Program Files\\nodejs""'})
    c = a.check(True)
    assert c["ready"] and [x["name"] for x in c["closed"]] == ["Ragnarok"]           # regula veche, pe alt port, nu ajunge
    for bad in ({"state": "Disabled"}, {"boot": False}, {"args": r"D:\alt\service.bat"}):
        lume.win["task"] = {**{"state": "Ready", "boot": True, "args": f'{lume.dir} C:\\Program Files\\nodejs'}, **bad}
        assert "task" in ids(a.check(True), False)
    lume.win["open"] = str(lume.dir)                                   # PowerShell întoarce un singur element fără listă
    assert "acl" in ids(a.check(True), False)


@pytest.mark.parametrize("text", [None, "{", '{"panel": {}}'])
def test_fara_config_nu_porneste(lume, text):
    p = lume.dir / "data" / "config.json"
    p.unlink() if text is None else p.write_text(text)
    with pytest.raises(a.SetupError):
        a.start("igm", True)
    assert not a._state["running"]


def test_descarcari_doar_de_la_producatori():
    for ok in (a.VC14, a.VC12, a.DIRECTX, "https://nodejs.org/dist/index.json", "https://download.visualstudio.microsoft.com/x"):
        assert a._allowed(ok)
    for bad in ("http://aka.ms/x", "https://aka.ms.rau.ro/x", "https://raumicrosoft.com/x", "https://nodejs.org.rau.ro/", "file:///c:/x"):
        assert not a._allowed(bad)


def test_semnatura(tmp_path, monkeypatch):
    f = tmp_path / "x.exe"
    for r in ({"status": "NotSigned", "who": ""}, {"status": "Valid", "who": "CN=Altcineva, O=Microsoft Corporation"}, {"status": "HashMismatch", "who": "CN=Microsoft Corporation, O=x"}):
        monkeypatch.setattr(winops, "ps", lambda *_a, r=r, **_k: r)
        with pytest.raises(a.SetupError):
            a._signed(f, a.MICROSOFT)
    monkeypatch.setattr(winops, "ps", lambda *_a, **_k: {"status": "Valid", "who": "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond"})
    a._signed(f, a.MICROSOFT)


def test_versiunea_node():
    v = [{"version": "v27.1.0", "lts": False, "files": ["win-x64-msi"]}, {"version": "v26.9.0", "lts": "L", "files": ["win-x64-msi"]},
         {"version": "v26.15.1", "lts": "L", "files": ["win-x64-msi"]}, {"version": "v26.16.0", "lts": "L", "files": ["linux-x64"]}]
    assert a.lts(v) == "v26.15.1"


def test_certificatul_e_cel_public():
    der = ssl.PEM_cert_to_DER_cert(a.AMAZON_PEM)
    assert hashlib.sha1(der).hexdigest().upper() == a.AMAZON_SHA1
    assert hashlib.sha256(der).hexdigest() == "8ecde6884f3d87b1125ba31ac3fcb13d7016de7f57cc904fe1cb97c6ae98196e"


def test_firewall(lume):
    a.firewall(lume.conf, False, False)
    r = json.loads(lume.calls[-1][1]["IN"])
    assert [(x["name"], x["proto"], x["port"], x["from"]) for x in r] == [("ArkManager-Panel", "TCP", 3737, "LocalSubnet")]
    a.firewall(lume.conf, True, True)
    assert [(x["name"], x["from"]) for x in json.loads(lume.calls[-1][1]["IN"])] == [("ArkManager-a1", "Any"), ("ArkManager-b2", "Any")]
    n = len(lume.calls)
    a.firewall(lume.conf, False, True)
    assert len(lume.calls) == n


def test_directx_cand_dxsetup_esueaza(lume, monkeypatch):
    """BLADE, 23.12.2026: DXSETUP a ieșit cu 4294967287 (-9). Fișierele se scot direct din pachet, iar motivul se vede în jurnal."""
    a.SYS32.mkdir()
    (a.SYS32 / "xinput1_3.dll").write_text("deja aici")
    (a.SYS32.parent / "Logs").mkdir()
    (a.SYS32.parent / "Logs" / "DirectX.log").write_text("dxupdate: Installed file x\ndxupdate: DXCheckTrust(): a.cab is not trusted: 800b0109.\n")
    monkeypatch.setattr(a, "_download", lambda u, n: a.WORK / n)
    monkeypatch.setattr(a, "_signed", lambda *x: None)
    ran = []

    def run(args, **k):
        ran.append(args)
        if args[0].endswith("expand.exe"):
            (Path(args[3]) / args[2][3:]).write_text("dll")
        return SimpleNamespace(returncode=4294967287 if args[0].endswith("DXSETUP.exe") else 0)
    monkeypatch.setattr(a.subprocess, "run", run)
    note = a.install_directx()
    assert "codul -9" in note and "not trusted: 800b0109" in note and "Installed file" not in note
    assert (a.SYS32 / "xinput1_3.dll").read_text() == "deja aici" and all((a.SYS32 / n).exists() for n in ("X3DAudio1_7.dll", "XAPOFX1_5.dll", "XAudio2_7.dll"))
    assert [Path(x[0]).name for x in ran][-1] == "regsvr32.exe" and sum(x[0].endswith("expand.exe") for x in ran) == 3


def test_tot_drumul(lume, monkeypatch):
    done = []
    for f in ("install_node", "install_vc", "install_directx", "install_cert", "protect"):
        monkeypatch.setattr(a, f, lambda *x, f=f: done.append(f))
    up = iter([False, False, False, True, True])
    monkeypatch.setattr(a, "listening", lambda p: next(up, True))
    monkeypatch.setattr(a.time, "sleep", lambda s: None)
    a._state["running"] = True
    a._run(lume.dir, "igm", True)
    s = a.state()
    assert s["done"] and not s["error"] and not s["running"], s
    assert done == ["install_vc", "install_vc", "install_directx", "install_cert"]
    task = next(x for c, x in lume.calls if c == a._TASK)
    assert task["ARGS"] == f'/c ""{lume.dir / "service.bat"}" "C:\\Program Files\\nodejs""' and task["T"] == "ARK Ascended Manager"
    assert any("Start-ScheduledTask" in c for c, _ in lume.calls)


def test_nu_raspunde(lume, monkeypatch):
    for f in ("install_vc", "install_directx", "install_cert"):
        monkeypatch.setattr(a, f, lambda *x: None)
    (lume.dir / "data" / "logs").mkdir()
    (lume.dir / "data" / "logs" / "manager.log").write_text("The panel password is: abc\nError: Cannot find module 'express'\n")
    t = iter(range(0, 10**6, 200))
    monkeypatch.setattr(a.time, "time", lambda: next(t))
    monkeypatch.setattr(a.time, "sleep", lambda s: None)
    a._run(lume.dir, "igm", False)
    assert "Cannot find module" in a._state["error"] and "abc" not in a._state["error"]
    assert time is a.time
