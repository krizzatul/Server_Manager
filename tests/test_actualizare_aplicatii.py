"""Actualizarea aplicațiilor din panou: ce se ține minte despre ultima actualizare."""
import io
import zipfile

import pytest

from app import appupdates, companion, dosare, hub


@pytest.fixture(params=["hub", "dosare"])
def ap(request, monkeypatch, tmp_path):
    """Aplicația, instalată la 1.0.0 într-un dosar de probă; pe GitHub e 1.1.0. rc = codul întors de instalare.ps1."""
    monkeypatch.setattr(appupdates, "FILE", tmp_path / "app_updates.json")
    d = tmp_path / "ap"
    d.mkdir()
    (d / "VERSION").write_text("1.0.0")
    M = hub if request.param == "hub" else dosare.APP
    mod = hub if request.param == "hub" else companion
    name = "eSurvey AI Hub" if request.param == "hub" else dosare.APP.name
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, c in {"app/main.py": f'"""{name}"""', "VERSION": "1.1.0", "instalare.ps1": "", "requirements.lock": "", "configurare.py": ""}.items():
            z.writestr("r/" + n, c)
    st = {"rc": 0, "zip": b.getvalue()}

    class P:
        stdout = [b"rand\n"]
        def __init__(self, *a, **k): pass
        def wait(self): return st["rc"]
    monkeypatch.setattr(mod.subprocess, "Popen", P)
    monkeypatch.setattr(mod.threading, "Thread", lambda target, args=(), **k: type("T", (), {"start": lambda s: target(*args)})())
    monkeypatch.setattr(M, "_gh", lambda p, *a, **k: b'{"sha": "%s"}' % (b"a" * 40) if p.startswith("commits") else st["zip"])
    monkeypatch.setattr(M, "INSTALL_DIR" if M is hub else "install_dir", d)
    monkeypatch.setattr(M, "find_dir", lambda: str(d))
    monkeypatch.setattr(M, "set_dir", lambda x: None)
    monkeypatch.setattr(M, "need_code", lambda: False)
    monkeypatch.setattr(M, "_python_ok" if M is hub else "python_ok", lambda: (True, "py"))
    if M is not hub:
        monkeypatch.setattr(M, "sync", lambda: None)
        monkeypatch.setattr(M, "_not_copying", lambda: None)
    st["go"] = lambda code="": M.install("", "", update=True, code=code)
    st["key"], st["inst"] = request.param, M._inst
    yield st
    M._inst.update(running=False, step="", log=[], error=None, done=False)
    M._upd.update(t=0.0)


def test_reusita_apoi_reinstalare(ap):
    ap["go"]()
    r = appupdates.last(ap["key"])
    assert ap["inst"]["done"] and (r["status"], r["from"], r["to"], r["error"]) == ("ok", "1.0.0", "1.1.0", "")
    ap["go"]()
    assert appupdates.last(ap["key"])["from"] == "1.1.0" and appupdates.last("alta") is None


def test_esec_la_instalare_se_tine_minte(ap):
    ap["rc"] = 1
    ap["go"]()
    r = appupdates.last(ap["key"])
    assert r["status"] == "failed" and r["to"] == "1.1.0" and "eșuat" in r["error"] and not ap["inst"]["running"]


def test_eroarea_dinaintea_copierii_nu_strica_istoricul(ap):
    ap["go"]()
    ap["go"]("AAAA-AAAA-AAAA-AAAA-AAAA")
    assert "Codul nu se potrivește" in ap["inst"]["error"] and appupdates.last(ap["key"])["status"] == "ok"
