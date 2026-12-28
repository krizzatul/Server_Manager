"""Starea copiilor pe care și le fac singure AI Hub și eSurvey Dosare: citire fără parole, avertismente, alerte, blocarea opririi lor."""
import json
import time
from datetime import datetime, timezone

import pytest

from app import alerts, alerts_services as A, ark, backup, companion, database, dosare, hub, safecopy
from app.appbackup import ARK, DOSARE, HUB


@pytest.fixture
def h(tmp_path, monkeypatch):
    d = tmp_path / "hub"
    (d / "data").mkdir(parents=True)
    monkeypatch.setattr(hub, "find_dir", lambda: str(d))
    monkeypatch.setattr(dosare.APP, "find_dir", lambda: None)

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
    s = HUB.read()
    assert s["enabled"] and s["last"]["status"] == "ok" and s["last"]["size"] == 5 and s["warn"] == s["error"] == ""
    assert "SECRET" not in json.dumps(safecopy.status()) and "nas_password" not in json.dumps(s)


def test_avertismente(h, monkeypatch):
    h(version="0.10.1")
    assert "0.10.1" in HUB.read()["warn"] and "0.11.0" in HUB.read()["warn"] and HUB.alert_item() is None
    h(enabled=False)
    assert "nu e pornită" in HUB.read()["warn"] and HUB.alert_item() is None
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    assert HUB.read()["found"] is False and not HUB.copying() and HUB.alert_item() is None


def test_fisiere_stricate(h, tmp_path):
    for t in ("{", "[1, null]", '{"a": 1}', ""):
        (tmp_path / "hub" / "data" / "backup_history.json").write_text(t, encoding="utf-8")
        (tmp_path / "hub" / "data" / "config.json").write_text(t, encoding="utf-8")
        assert HUB.read()["warn"] and not HUB.copying()


def test_esec_anuntat_dupa_ce_hubul_renunta(h):
    def e(*hist):
        h(hist=hist)
        return HUB.alert_item()["error"]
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
    assert not HUB.copying()                                # rămasă de la un Hub oprit la mijloc
    h(hist=[_c("running", kind="restaurare")])
    assert HUB.copying()
    monkeypatch.setattr(hub, "INSTALL_DIR", tmp_path / "hub")
    with pytest.raises(hub.HubError, match="copia de siguranță"):
        hub.install("", "", update=True, code="ABCD-EFGH-IJKL-MNOP-QRST")
    assert not hub._inst["running"]


# ------------------------------------------------------------ eSurvey Dosare
@pytest.fixture
def ds(tmp_path, monkeypatch):
    d = tmp_path / "dosare"
    (d / "data").mkdir(parents=True)
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    monkeypatch.setattr(dosare.APP, "find_dir", lambda: str(d))

    def scrie(version="1.3.2", hist=(), **b):
        (d / "VERSION").write_text(version, encoding="utf-8")
        b = {"enabled": True, "time": "12:00", "times": ["20:00", "12:00"], "days": [0, 1, 2, 3, 4], "dest": "D:\\Backup Dosare", "keep": 60,
             "changed": int(time.time()) - 9 * 86400, "passphrase": "dpapi:SECRET1", **b}
        (d / "data" / "config.json").write_text(json.dumps({"backup": b}), encoding="utf-8")
        (d / "data" / "backup_history.json").write_text(json.dumps(list(hist)), encoding="utf-8")
    scrie()
    return scrie


def _d(status="ok", ago=0.0, **k):
    return _c(status, ago, **{"trigger": "program", "file": "dosare_backup_2026-12-23_1200.esdos", "slot": "x", "tries": 1, **k})


def test_dosare_stare(ds):
    ds(hist=[_d(ago=1)])
    s = DOSARE.read()
    assert s["times"] == ["12:00", "20:00"] and s["days"] == [0, 1, 2, 3, 4] and s["keep"] == 60
    assert s["last"]["status"] == "ok" and s["warn"] == s["error"] == "" and "SECRET" not in json.dumps(safecopy.status())
    ds(hist=[_d(file="dosare_backup_2026-12-23_1200.json.gz")])
    assert "nu sunt criptate" in DOSARE.read()["warn"]
    ds(enabled=False)
    assert "nu e pornită" in DOSARE.read()["warn"] and DOSARE.alert_item() is None


def test_dosare_esec(ds):
    def e(*hist):
        ds(hist=hist)
        return DOSARE.alert_item()["error"]
    assert e(_d("error", 0.1), _d(ago=24)) == ""                       # reia peste 15 minute
    assert e(_d("error", 0.1, tries=3), _d(ago=24)) == "disc plin"     # reluările stau pe aceeași linie
    assert e(_d("running"), _d("error", 0.3), _d(ago=24)) == ""
    assert e(_d("error", 1), _d(ago=24)) == "disc plin"                # nu a mai reluat
    assert e(_d("error", 0.1, trigger="manual"), _d(ago=24)) == "disc plin"


def test_mai_multe_ore():
    now = datetime(2026, 12, 22, 15, 0)      # marți
    job = {"enabled": True, "days": [0, 1, 2, 3, 4], "time": ["12:00", "20:00"], "changed": "2026-12-01T00:00:00"}
    assert A.missed(job, "2026-12-21T20:00:10", now) == datetime(2026, 12, 22, 12, 0)
    assert A.missed(job, "2026-12-22T12:00:10", now) is None
    assert A.missed(job, "2026-12-21T20:00:10", now.replace(hour=13)) is None


def test_dosare_nu_e_oprita_in_timpul_copiei(ds, monkeypatch, tmp_path):
    ds(hist=[_d("running")])
    monkeypatch.setattr(dosare.APP, "install_dir", tmp_path / "dosare")
    with pytest.raises(companion.AppError, match="copia de siguranță"):
        dosare.APP.install("", "", update=True, code="ABCD-EFGH-IJKL-MNOP-QRST")
    assert not dosare.APP._inst["running"]


# ------------------------------------------------------------ ARK Manager
@pytest.fixture
def am(tmp_path, monkeypatch):
    d = tmp_path / "ESRV ARK" / "Manager"
    (d / "data").mkdir(parents=True)
    (d / "src").mkdir()
    (d / "src" / "appbackup.js").write_text("//")
    (d / "version.txt").write_text("932df42868f493a5df25c3fb7cbe9ede26b55b1c|2026-12-23T15:50:12+00:00|Encrypted backup")
    monkeypatch.setattr(hub, "find_dir", lambda: None)
    monkeypatch.setattr(dosare.APP, "find_dir", lambda: None)
    monkeypatch.setattr(ark, "find_dir", lambda: str(d))

    def scrie(hist=(), **b):
        b = {"enabled": True, "time": "04:00", "days": [0, 1, 2, 3, 4, 5, 6], "dest": "E:\\Copii ARK", "keep": 14, "changed": int(time.time()) - 9 * 86400, **b}
        (d / "data" / "config.json").write_text(json.dumps({"backup": b, "backupKey": {"key": "SECRET1"}, "servers": []}), encoding="utf-8")
        (d / "data" / "backup_history.json").write_text(json.dumps(list(hist)), encoding="utf-8")
        return d
    scrie()
    return scrie


def _u(status="ok", ago=0.0, **k):
    """Ca ARK Manager: ora în UTC, cu milisecunde."""
    c = _c(status, ago, file="ark-manager_x.arkbak", **k)
    return {**c, "time": datetime.fromtimestamp(c["ts"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123Z")}


def test_ark_stare(am, monkeypatch):
    if hasattr(time, "tzset"):
        monkeypatch.setenv("TZ", "Europe/Bucharest")
        time.tzset()
    x = _u(ago=1)
    am([x])
    s = ARK.read()
    assert s["enabled"] and s["warn"] == s["error"] == "" and s["version"].startswith("932df42")
    assert s["last"]["time"] == s["last_ok"] == datetime.fromtimestamp(x["ts"]).isoformat(timespec="seconds")       # ora locală, nu UTC
    assert "SECRET" not in json.dumps(safecopy.status())
    assert A.missed(ARK.alert_item()["job"], ARK.alert_item()["last"], datetime.now()) is None
    am([_u("error", 0.1), _u(ago=24)])
    assert ARK.alert_item()["error"] == ""                              # reia singur la 30 de minute
    am([_u("error", 0.1), _u("error", 0.6), _u("error", 1.1), _u(ago=24)])
    assert ARK.alert_item()["error"] == "disc plin"


def test_ark_fara_copie_proprie(am):
    d = am(enabled=False)
    assert "nu e pornită" in ARK.read()["warn"] and ARK.alert_item() is None
    (d / "src" / "appbackup.js").unlink()
    am()
    s = ARK.read()
    assert "Actualizează managerul" in s["warn"] and not s["enabled"] and not s["supported"]
