"""Alertele noi: backup eșuat sau ratat, Hub, Ollama, certificate, IP public."""
import json
from datetime import datetime, timedelta

import pytest

from app import ai, alerts, alerts_services as A, backup, database, hub, publicaccess, safecopy, website
from app.config import CONFIG

NOW = datetime(2026, 12, 22, 12, 0)     # marți


@pytest.fixture
def trimise(monkeypatch):
    out = []
    monkeypatch.setattr(alerts, "notify", lambda ev, title, *a, **k: out.append((ev, title)))
    return out


def _job(**k):
    return {"id": "j1", "name": "Lucrari", "enabled": True, "days": list(range(7)), "time": "02:00", "last_run": None,
            "last_status": None, **k}


def test_backup_ratat():
    ieri, azi = "2026-12-21T02:00:05", "2026-12-22T02:00:05"
    assert A.missed(_job(), ieri, NOW) == datetime(2026, 12, 22, 2, 0)
    assert A.missed(_job(), azi, NOW) is None
    assert A.missed(_job(enabled=False), ieri, NOW) is None
    assert A.missed(_job(time="11:00"), "2026-12-21T11:00:05", NOW) is None        # încă în cele 2 ore de toleranță
    assert A.missed(_job(days=[0]), "2026-12-21T02:00:05", NOW) is None             # doar lunea
    assert A.missed(_job(changed="2026-12-22T09:00:00"), ieri, NOW) is None         # ora tocmai a fost mutată
    assert A.missed(_job(changed="2026-12-20T09:00:00"), None, NOW) == datetime(2026, 12, 22, 2, 0)   # n-a rulat niciodată
    assert A.missed(_job(), None, NOW) is None                                      # lucrare veche, fără dată de creare


def test_backup_esuat_apoi_reusit(tmp_path, monkeypatch, trimise):
    jobs, hist = tmp_path / "j.json", tmp_path / "h.json"
    monkeypatch.setattr(backup, "BACKUP_JOBS_FILE", jobs)
    monkeypatch.setattr(A, "BACKUP_HISTORY_FILE", hist)
    monkeypatch.setattr(database, "HISTORY_FILE", tmp_path / "d.json")
    monkeypatch.setattr(safecopy, "HISTORY_FILE", tmp_path / "s.json")
    acum = datetime.now().isoformat(timespec="seconds")
    st = {"active": {}}
    hist.write_text(json.dumps([{"job": "j1", "error": "disc plin"}]), encoding="utf-8")
    for status in ("error", "error", "ok"):
        jobs.write_text(json.dumps([_job(last_run=acum, last_status=status)]), encoding="utf-8")
        A.backups(st, alerts._cond)
    assert [t for _, t in trimise][0] == "Backup-ul „Lucrari” a eșuat" and len(trimise) == 2
    (tmp_path / "s.json").write_text(json.dumps([{"time": acum, "status": "error", "error": "x"}]), encoding="utf-8")
    (tmp_path / "d.json").write_text(json.dumps([{"time": acum, "status": "error", "results": []}]), encoding="utf-8")
    A.backups(st, alerts._cond)
    assert [t for _, t in trimise][2:] == ["Backup-ul bazelor de date a eșuat", "Backup-ul setărilor a eșuat"]
    # lucrarea ștearsă nu lasă o alertă agățată
    jobs.write_text(json.dumps([_job(last_run=acum, last_status="error")]), encoding="utf-8")
    A.backups(st, alerts._cond)
    jobs.write_text("[]", encoding="utf-8")
    A.backups(st, alerts._cond)
    assert "backup:j1" not in st["active"]


def test_hub_oprit(monkeypatch, trimise):
    up = {"v": False}
    monkeypatch.setattr(hub, "overview", lambda: {"found": True, "running": up["v"], "dir": "C:\\H"})
    st = {"active": {}}
    for _ in range(5):
        A.ai_hub(st, alerts._cond)
    assert not trimise
    A.ai_hub(st, alerts._cond)
    assert trimise[0] == ("hub_down", "eSurvey AI Hub nu răspunde")
    monkeypatch.setitem(hub._watch, "paused", True)      # restaurare în curs: nu se numără
    A.ai_hub({"active": {}}, alerts._cond)
    monkeypatch.setitem(hub._watch, "paused", False)
    up["v"] = True
    A.ai_hub(st, alerts._cond)
    assert len(trimise) == 2


def test_ollama_pe_procesor(monkeypatch, trimise, tmp_path):
    (tmp_path / "o.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(A, "IS_WINDOWS", True)
    monkeypatch.setattr(ai, "_exe", lambda: tmp_path / "o.exe")
    monkeypatch.setattr(ai, "running", lambda: True)
    monkeypatch.setattr(ai, "driver_ok", lambda: True)
    monkeypatch.setattr(ai, "compute_info", lambda: {"compute_gpu": None})
    st = {"active": {}}
    for _ in range(12):
        A.ollama(st, alerts._cond)
    assert not trimise                                    # necunoscut nu înseamnă „pe procesor”
    monkeypatch.setattr(ai, "compute_info", lambda: {"compute_gpu": False})
    for _ in range(10):
        A.ollama(st, alerts._cond)
    assert [t for _, t in trimise] == ["Ollama rulează pe procesor, nu pe placa video"]


def test_certificat(monkeypatch, trimise):
    exp = lambda z: (datetime.now() + timedelta(days=z, hours=1)).strftime("%Y-%m-%d")  # noqa: E731
    monkeypatch.setitem(CONFIG, "public", {"active": True, "domain": "panou.x", "port": 8443})
    monkeypatch.setitem(CONFIG, "site", {})
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    monkeypatch.setattr(publicaccess, "cert_for", lambda d, p: {"ok": True, "expires": exp(40)})
    A.certificates({"active": {}}, alerts._cond)
    assert not trimise
    monkeypatch.setattr(publicaccess, "cert_for", lambda d, p: {"ok": True, "expires": exp(8)})
    st = {"active": {}}
    A.certificates(st, alerts._cond)
    A.certificates(st, alerts._cond)
    assert len(trimise) == 1 and trimise[0][0] == "cert_expiry" and "panou.x" in trimise[0][1]


def test_ip_public(monkeypatch, trimise):
    ip = {"v": "82.76.238.113"}
    monkeypatch.setitem(CONFIG, "site", {})
    monkeypatch.setattr(website, "public_ip", lambda: ip["v"])
    st, send = {}, alerts.notify
    A.public_ip(st, send)
    for v in ("", "<html>eroare</html>"):                 # fără internet sau răspuns străin: nu e o schimbare
        ip["v"] = v
        A.public_ip(st, send)
    assert not trimise
    ip["v"] = "82.76.1.1"
    A.public_ip(st, send)
    A.public_ip(st, send)
    assert trimise == [("ip_changed", "IP-ul public s-a schimbat: 82.76.1.1")]


def test_o_verificare_cazuta_nu_le_opreste_pe_celelalte(monkeypatch):
    rulate = []
    for n in ("backups", "ai_hub", "ollama", "certificates", "public_ip"):
        def f(st, how, n=n):
            rulate.append(n)
            raise RuntimeError(n)
        f.__name__ = n
        monkeypatch.setattr(A, n, f)
    A.check({})
    assert len(rulate) == 5


def test_ip_nou_nu_se_pierde(tmp_path, monkeypatch, trimise):
    """Bucla de alerte își salvează starea fără să șteargă IP-urile adăugate între timp la autentificare."""
    monkeypatch.setattr(alerts, "STATE_FILE", tmp_path / "s.json")
    st = {"active": {}, "seen_ips": {"igm": ["1.1.1.1"]}}
    (tmp_path / "s.json").write_text(json.dumps(st), encoding="utf-8")
    alerts.on_login("igm", "2.2.2.2")
    alerts._save_state(st)
    alerts.on_login("igm", "2.2.2.2")
    assert [e for e, _ in trimise] == ["login_new_ip", "login"]
    assert json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))["seen_ips"]["igm"] == ["1.1.1.1", "2.2.2.2"]
