"""Starea copiei pe care și-o face singur AI Hub: citire fără parole, avertismente, alerte, blocarea opririi Hub-ului."""
import json
import time
from datetime import datetime

import pytest

from app import alerts, alerts_services as A, backup, database, hub, hubbackup, safecopy


@pytest.fixture
def h(tmp_path, monkeypatch):
    d = tmp_path / "hub"
    (d / "data").mkdir(parents=True)
    monkeypatch.setattr(hub, "find_dir", lambda: str(d))

    def scrie(version="0.11.0", hist=(), **b):
        (d / "VERSION").write_text(version, encoding="utf-8")
        b = {"enabled": True, "time": "02:30", "dest": r"\\nas\copii", "keep": 14, "changed": time.time() - 5 * 86400,
             "passphrase": "dpapi:SECRET1", "nas_password": "dpapi:SECRET2", **b}
        (d / "data" / "config.json").write_text(json.dumps({"backup": b}), encoding="utf-8")
        (d / "data" / "backup_history.json").write_text(json.dumps(list(hist)), encoding="utf-8")
    scrie()
    return scrie


def _c(status="ok", ago=0.0, **k):
    ts = time.time() - ago * 3600
    return {"kind": "copie", "trigger": "programat", "status": status, "ts": ts, "time": datetime.fromtimestamp(ts).isoformat(timespec="seconds"),
            "error": "disc plin" if status == "error" else "", "file": "a.hubsafe", "size": 5, **k}


def test_stare_fara_parole(h):
    h(hist=[_c(kind="restaurare", status="error"), _c(ago=1)])
    s = hubbackup.read()
    assert s["enabled"] and s["last"]["status"] == "ok" and s["last"]["size"] == 5 and s["warn"] == s["error"] == ""
    assert "SECRET" not in json.dumps(safecopy.status()) and "nas_password" not in json.dumps(s)


def test_avertismente(h, monkeypatch):
    h(version="0.10.1")
    assert "0.10.1" in hubbackup.read()["warn"] and "0.11.0" in hubbackup.read()["warn"] and hubbackup.alert_item() is None
    h(enabled=False)
    assert "nu e pornită" in hubbackup.read()["warn"] and hubbackup.alert_item() is None
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    assert hubbackup.read() == {"found": False} and not hubbackup.copying() and hubbackup.alert_item() is None


def test_fisiere_stricate(h, tmp_path):
    for t in ("{", "[1, null]", '{"a": 1}', ""):
        (tmp_path / "hub" / "data" / "backup_history.json").write_text(t, encoding="utf-8")
        (tmp_path / "hub" / "data" / "config.json").write_text(t, encoding="utf-8")
        assert hubbackup.read()["warn"] and not hubbackup.copying()


def test_esec_anuntat_dupa_ce_hubul_renunta(h):
    def e(*hist):
        h(hist=hist)
        return hubbackup.alert_item()["error"]
    assert e(_c("error", 0.1), _c(ago=24)) == ""                                   # mai încearcă peste o oră
    assert e(_c("running"), _c("error", 1.5), _c(ago=24)) == ""                    # chiar acum reia
    assert e(_c("error", 0.1), _c("error", 1.1), _c("error", 2.1), _c(ago=24)) == "disc plin"
    assert e(_c("error", 2), _c(ago=24)) == "disc plin"                            # nu a mai reluat
    assert e(_c("error", 0.1, trigger="manual"), _c(ago=24)) == "disc plin"
    assert e(_c(), _c("error", 1)) == ""
    assert "Întreruptă" in e(_c("running", 13))


def test_alerta_ratat_si_esuat(h, tmp_path, monkeypatch):
    out = []
    monkeypatch.setattr(alerts, "notify", lambda ev, title, *a, **k: out.append(title))
    monkeypatch.setattr(backup, "BACKUP_JOBS_FILE", tmp_path / "j.json")
    monkeypatch.setattr(A, "BACKUP_HISTORY_FILE", tmp_path / "bh.json")
    monkeypatch.setattr(database, "HISTORY_FILE", tmp_path / "d.json")
    monkeypatch.setattr(safecopy, "HISTORY_FILE", tmp_path / "s.json")
    st = {"active": {}}
    h(hist=[_c(ago=60)])
    for _ in range(9):
        A.backups(st, alerts._cond)
    assert not out                                                # după o repornire, Hub-ul recuperează singur ora ratată
    A.backups(st, alerts._cond)
    assert out == ["Backup-ul eSurvey AI Hub nu a rulat"]
    h(hist=[_c("error", 0.1), _c("error", 1.2), _c("error", 2.3)])
    A.backups(st, alerts._cond)
    assert "Backup-ul eSurvey AI Hub a eșuat" in out
    h(changed=time.time())                                        # abia pornită: nimic de anunțat
    st = {"active": {}}
    n = len(out)
    for _ in range(12):
        A.backups(st, alerts._cond)
    assert len(out) == n


def test_hubul_nu_e_oprit_in_timpul_copiei(h, monkeypatch, tmp_path):
    h(hist=[_c("running", 13)])
    assert not hubbackup.copying()                                # rămasă de la un Hub oprit la mijloc
    h(hist=[_c("running", kind="restaurare")])
    assert hubbackup.copying()
    monkeypatch.setattr(hub, "INSTALL_DIR", tmp_path / "hub")
    with pytest.raises(hub.HubError, match="copia de siguranță"):
        hub.install("", "", update=True)
    assert not hub._inst["running"]
