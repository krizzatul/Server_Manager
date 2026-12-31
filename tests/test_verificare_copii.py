"""Verificarea „Copii de siguranță” din Securitate vede toate copiile, nu doar joburile din Backup."""
import json
import time
from datetime import datetime

import pytest

from app import appbackup, ark, backup, backupcheck, database, dosare, hub, reinstall, safecopy
from app.config import CONFIG


def iso(ago_h=1.0):
    return datetime.fromtimestamp(time.time() - ago_h * 3600).isoformat(timespec="seconds")


@pytest.fixture
def lume(tmp_path, monkeypatch):
    """Tot ce se poate salva, cu o copie reușită acum o oră pe alt disc."""
    dirs = {}
    for k, v in (("hub", "0.19.3"), ("dosare", "1.7.0")):
        d = dirs[k] = tmp_path / k
        (d / "data").mkdir(parents=True)
        (d / "VERSION").write_text(v, encoding="utf-8")
    monkeypatch.setattr(hub, "find_dir", lambda: str(dirs["hub"]))
    monkeypatch.setattr(dosare.APP, "find_dir", lambda: str(dirs["dosare"]))
    monkeypatch.setattr(ark, "find_dir", lambda: None)
    monkeypatch.setattr(reinstall, "_disk_of", lambda p: "rețea" if str(p).startswith("\\\\") else {"C": 0, "D": 1}.get(str(p)[:1]))
    monkeypatch.setattr(backup.backups, "jobs", lambda: list(w.jobs))
    monkeypatch.setattr(safecopy, "history", lambda: list(w.panou))
    monkeypatch.setattr(database, "HISTORY_FILE", tmp_path / "db.json")
    monkeypatch.setitem(CONFIG, "safecopy", {"enabled": True, "dest": r"D:\copii", "passphrase": "x" * 12})
    monkeypatch.setitem(CONFIG, "db", {"password": "x", "backup": {"enabled": True, "dest": r"D:\bd", "days": list(range(7)), "time": "02:00", "keep": 7, "databases": []}})

    class W:
        jobs, panou = [], [{"time": iso(), "status": "ok"}]

        def app(self, key, ago=1.0, status="ok", file="a.safe", **b):
            c = {"enabled": True, "dest": r"\\nas\copii", "changed": 1, "passphrase": "dpapi:SECRET1", **b}
            (dirs[key] / "data" / "config.json").write_text(json.dumps({"backup": c}), encoding="utf-8")
            h = [{"kind": "copie", "status": status, "ts": time.time() - ago * 3600, "time": iso(ago), "file": file, "error": "" if status == "ok" else "disc plin"}]
            (dirs[key] / "data" / "backup_history.json").write_text(json.dumps(h), encoding="utf-8")

        def db(self, *h):
            (tmp_path / "db.json").write_text(json.dumps([{"time": iso(a), "status": s} for a, s in h]), encoding="utf-8")

        def levels(self):
            r = backupcheck.check()
            return r["status"], {x["name"]: x["level"] for x in r["rows"]}
    w = W()
    w.app("hub"); w.app("dosare"); w.db((1, "ok"))
    return w


OK = {"Setările panoului": "ok", "eSurvey AI Hub": "ok", "eSurvey Dosare": "ok", "Bazele de date": "ok", "Alte foldere": "info"}


def test_totul_salvat_fara_joburi_nu_mai_e_problema(lume):
    assert lume.levels() == ("ok", OK)
    r = backupcheck.check()
    assert r["detail"] == "4 din 4 copii sunt în regulă" and "SECRET" not in json.dumps(r)


def test_ce_nu_e_salvat_se_vede(lume):
    lume.app("dosare", enabled=False)
    assert lume.levels() == ("bad", {**OK, "eSurvey Dosare": "bad"})
    assert backupcheck.check()["detail"] == "3 din 4 copii sunt în regulă · de rezolvat: eSurvey Dosare"
    lume.app("dosare", dest=r"C:\copii")                                    # pe discul Windows-ului
    lume.app("hub", ago=72)                                                 # veche
    assert lume.levels() == ("bad", {**OK, "eSurvey Dosare": "bad", "eSurvey AI Hub": "warn"})
    lume.app("dosare", file="a.json.gz"); lume.app("hub")                   # se face, dar necriptată
    assert lume.levels() == ("warn", {**OK, "eSurvey Dosare": "warn"})


def test_panoul_si_bazele(lume, monkeypatch):
    lume.panou = [{"time": iso(1), "status": "error", "error": "x"}, {"time": iso(25), "status": "ok"}]
    lume.db((1, "error"), (25, "ok"))
    assert lume.levels() == ("warn", {**OK, "Setările panoului": "warn", "Bazele de date": "warn"})
    lume.panou = []
    lume.db()
    assert lume.levels() == ("bad", {**OK, "Setările panoului": "bad", "Bazele de date": "bad"})
    monkeypatch.setitem(CONFIG, "safecopy", {})
    CONFIG["db"]["backup"]["enabled"] = False
    assert lume.levels()[0] == "bad"


def test_joburile_din_backup(lume):
    j = {"name": "Lucrări", "source": "D:\\L", "dest": "\\\\nas\\L", "enabled": True, "days": list(range(7)), "last_status": "ok", "last_run": iso()}
    for change, level in (({}, "ok"), ({"last_status": "error"}, "warn"), ({"last_run": iso(60)}, "warn"), ({"last_run": None}, "warn"),
                          ({"last_run": iso(60), "days": [4]}, "ok"), ({"enabled": False}, "warn")):
        lume.jobs = [{**j, **change}]
        assert lume.levels() == (level, {**OK, "Alte foldere": level}), change


def test_o_eroare_nu_opreste_verificarea(lume, monkeypatch):
    monkeypatch.setattr(appbackup.AppBackup, "read", lambda self: 1 / 0)
    st, lv = lume.levels()
    assert st == "warn" and lv["AI Hub"] == lv["eSurvey Dosare"] == "warn" and lv["Setările panoului"] == "ok"


def test_nimic_salvat(lume, monkeypatch):
    monkeypatch.setattr(backupcheck, "PARTS", backupcheck.PARTS[-1:])
    assert lume.levels()[0] == "bad"
