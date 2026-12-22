"""Copia criptată a setărilor panoului și a datelor AI Hub: conținut, criptare, restaurare, refuzuri."""
import json
import sys
from pathlib import Path

import pytest

from app import hub, safecopy, secretbox
from app.config import CONFIG

PW = "o parola lunga de test"


def _fake_dpapi(monkeypatch):
    """DPAPI simulat: cheia depinde de „mașină” și de entropie, ca pe Windows."""
    machine = {"id": "blade-vechi"}

    def call(protect, data, entropy=None):
        tag = f"{machine['id']}|{(entropy or secretbox._ENTROPY).decode()}|".encode()
        if protect:
            return tag + data
        if not data.startswith(tag):
            raise OSError(5, "cheie greșită")
        return data[len(tag):]
    monkeypatch.setattr(secretbox, "_call", call)
    monkeypatch.setattr(secretbox, "available", lambda: True)
    return machine


@pytest.fixture
def lume(tmp_path, monkeypatch):
    machine = _fake_dpapi(monkeypatch)
    data, h, dest = tmp_path / "data", tmp_path / "hub", tmp_path / "copii"
    (h / "data" / "chats" / "ana").mkdir(parents=True)
    data.mkdir(), dest.mkdir()
    old, tasks = dict(CONFIG), []
    for n in ("CONFIG_FILE", "USERS_FILE", "HISTORY_FILE"):
        p = data / {"CONFIG_FILE": "config.json", "USERS_FILE": "users.json", "HISTORY_FILE": "h.json"}[n]
        monkeypatch.setattr(safecopy, n, p)
    monkeypatch.setattr("app.config.CONFIG_FILE", data / "config.json")
    monkeypatch.setattr(safecopy, "DATA_DIR", data)
    monkeypatch.setattr(hub, "find_dir", lambda: str(h))
    monkeypatch.setattr(hub, "known_dirs", lambda: [str(h)])
    monkeypatch.setattr(hub, "overview", lambda: {"found": True, "running": False})
    monkeypatch.setattr(safecopy, "_hub_task", lambda verb: tasks.append(verb))
    CONFIG.update(file_roots=[str(tmp_path)], port=8443, idrac={"password": "secret-idrac"}, alerts={"discord": {"webhook": "https://w"}})
    safecopy.save_cfg({"dest": str(dest), "passphrase": PW, "enabled": True, "keep": 2})
    (data / "users.json").write_text(json.dumps(secretbox.users_for_disk({"igm": {"hash": "H", "totp": "TOTPPANOU"}})), encoding="utf-8")
    (data / "backup_jobs.json").write_text('[{"id": "a"}]', encoding="utf-8")
    (data / "crash.log").write_text("nu intră", encoding="utf-8")
    hd = h / "data"
    (h / "VERSION").write_text("0.2.8", encoding="utf-8")
    (hd / "config.json").write_text(json.dumps({"port": 8600, "name": "hub.x", "update": {"token": secretbox.protect("TOKENHUB", safecopy.HUB_ENTROPY)}}), encoding="utf-8")
    (hd / "users.json").write_text(json.dumps({"ana": {"totp": secretbox.protect("TOTPHUB", safecopy.HUB_ENTROPY)}, "dan": {}}), encoding="utf-8")
    (hd / "chats" / "ana" / "1.json").write_text('{"t": "conversație"}', encoding="utf-8")
    (hd / "hub.log").write_text("nu intră", encoding="utf-8")
    yield {"data": data, "hub": hd, "dest": dest, "machine": machine, "tasks": tasks}
    CONFIG.clear()
    CONFIG.update(old)


def _one(lume) -> Path:
    r = safecopy.run()
    assert r["status"] == "ok", r["error"]
    return lume["dest"] / r["file"]


def test_criptata_si_completa(lume):
    f = _one(lume)
    raw = f.read_bytes()
    for s in (b"secret-idrac", b"TOTPPANOU", b"TOKENHUB", b"igm", b"manifest"):
        assert s not in raw
    man, items = safecopy._unpack(raw, PW)
    assert man["accounts"] == ["igm"] and man["hub_accounts"] == ["ana", "dan"] and man["hub_chats"] == 1
    assert {"panou/config.json", "panou/users.json", "panou/backup_jobs.json", "hub/chats/ana/1.json"} <= set(items)
    assert not any(n.endswith("hub.log") or n.endswith("crash.log") for n in items)
    assert json.loads(items["panou/config.json"])["idrac"]["password"] == "secret-idrac"
    assert b"dpapi:" not in b"".join(items.values())


def test_parola_gresita_si_fisier_modificat(lume):
    f = _one(lume)
    with pytest.raises(safecopy.SafeError, match="Parolă greșită"):
        safecopy.inspect(f.name, "alta parola lunga")
    b = bytearray(f.read_bytes())
    b[-20] ^= 1
    f.write_bytes(bytes(b))
    with pytest.raises(safecopy.SafeError, match="deteriorat"):
        safecopy.inspect(f.name, PW)
    for bad in ("../x", "config.json", "setari_2026-01-01_000000.smsafe/../../x", ""):
        with pytest.raises(safecopy.SafeError):
            safecopy.inspect(bad, PW)


def test_restaurare_pe_alt_windows(lume):
    f = _one(lume)
    # Windows reinstalat: altă cheie DPAPI, alt cont, alt port, Hub gol cu o conversație nouă
    lume["machine"]["id"] = "blade-nou"
    dest = CONFIG["safecopy"]["dest"]
    CONFIG.clear()
    CONFIG.update(file_roots=[str(lume["dest"])], port=9443, tls=True, safecopy={"dest": dest}, nou=1)
    (lume["data"] / "users.json").write_text('{"temp": {}}', encoding="utf-8")
    (lume["hub"] / "config.json").write_text('{"port": 8700}', encoding="utf-8")
    (lume["hub"] / "chats" / "ana" / "1.json").unlink()
    (lume["hub"] / "chats" / "ana" / "2.json").write_text("nouă", encoding="utf-8")
    assert safecopy.restore(f.name, PW, True, True) == {"panel": True, "hub": True, "dosare": False}
    assert CONFIG["port"] == 9443 and CONFIG["idrac"]["password"] == "secret-idrac" and "nou" not in CONFIG
    disk = json.loads((lume["data"] / "config.json").read_text(encoding="utf-8"))
    assert disk["idrac"]["password"].startswith("dpapi:") and disk["safecopy"]["passphrase"].startswith("dpapi:")
    assert secretbox.reveal(disk["idrac"]["password"]) == "secret-idrac"
    users = json.loads((lume["data"] / "users.json").read_text(encoding="utf-8"))
    assert list(users) == ["igm"] and secretbox.reveal(users["igm"]["totp"]) == "TOTPPANOU"
    hc = json.loads((lume["hub"] / "config.json").read_text(encoding="utf-8"))
    assert hc["port"] == 8700 and hc["name"] == "hub.x"
    assert secretbox.reveal(hc["update"]["token"], safecopy.HUB_ENTROPY) == "TOKENHUB"
    hu = json.loads((lume["hub"] / "users.json").read_text(encoding="utf-8"))
    assert secretbox.reveal(hu["ana"]["totp"], safecopy.HUB_ENTROPY) == "TOTPHUB"
    assert (lume["hub"] / "chats" / "ana" / "1.json").exists() and (lume["hub"] / "chats" / "ana" / "2.json").exists()
    assert (lume["data"] / "inainte_de_restaurare" / "users.json").read_text(encoding="utf-8") == '{"temp": {}}'
    assert not hub._watch["paused"] and not safecopy._state["running"]
    assert lume["tasks"] == ["Stop", "Start"]
    # copia de dinainte nu intră în următoarea copie
    assert not any("inainte_de" in n for n in safecopy.collect(True)[1])


def test_secret_nedecriptabil_opreste_copia(lume):
    lume["machine"]["id"] = "alt-windows"
    r = safecopy.run()
    assert r["status"] == "error" and "decripta" in r["error"]
    assert not list(lume["dest"].iterdir())


def test_hub_care_nu_se_opreste(lume, monkeypatch):
    f = _one(lume)
    monkeypatch.setattr(hub, "overview", lambda: {"running": True})
    monkeypatch.setattr(safecopy, "_hub_wait_stopped", lambda sec=0, w=safecopy._hub_wait_stopped: w(0))
    (lume["hub"] / "users.json").write_text('{"x": {}}', encoding="utf-8")
    with pytest.raises(safecopy.SafeError, match="nu s-a oprit"):
        safecopy.restore(f.name, PW, True, True)
    assert (lume["hub"] / "users.json").read_text(encoding="utf-8") == '{"x": {}}' and not hub._watch["paused"]
    assert "igm" in (lume["data"] / "users.json").read_text(encoding="utf-8")


def test_pastreaza_ultimele(lume):
    for d in ("01", "02", "03"):
        (lume["dest"] / f"setari_2026-01-{d}_000000.smsafe").write_text("x", encoding="utf-8")
    (lume["dest"] / "altceva.smsafe").write_text("x", encoding="utf-8")
    f = _one(lume)
    assert sorted(p.name for p in lume["dest"].iterdir()) == ["altceva.smsafe", "setari_2026-01-03_000000.smsafe", f.name]


def test_parola_nu_ajunge_in_browser(lume, login):
    r = login.get("/api/safecopy")
    assert r.status_code == 200 and PW not in r.text and r.json()["has_passphrase"] is True
    assert login.post("/api/safecopy", json={"dest": str(lume["dest"]), "passphrase": "scurta"}).status_code == 400
    assert login.post("/api/safecopy", json={"dest": str(lume["data"].parent / "hub" / "data")}).status_code == 400
    assert login.post("/api/safecopy/restore", json={"name": "x", "panel": True}).status_code == 400


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI există doar pe Windows")
def test_dpapi_real_cu_entropia_hubului():
    v = secretbox.protect("TOKENHUB", safecopy.HUB_ENTROPY)
    assert v.startswith("dpapi:") and secretbox.reveal(v, safecopy.HUB_ENTROPY) == "TOKENHUB"
    assert secretbox.reveal(v) == ""


def _baza(lume, n):
    import sqlite3
    con = sqlite3.connect(lume["hub"] / "documente.db")
    con.execute("CREATE TABLE IF NOT EXISTS t (x)")
    con.execute("DELETE FROM t")
    con.execute("INSERT INTO t VALUES (?)", (n,))
    con.commit()
    return con


def test_documentele_hubului(lume):
    con = _baza(lume, 1)
    (lume["hub"] / "documente" / "_primire").mkdir(parents=True)
    (lume["hub"] / "documente" / "_primire" / "x").write_text("pe jumătate", encoding="utf-8")
    (lume["hub"] / "documente" / "a.pdf").write_text("pdf", encoding="utf-8")
    con.execute("INSERT INTO t VALUES (99)")            # scriere neterminată în timpul copiei: nu intră
    f = _one(lume)
    con.rollback()
    con.close()
    items = safecopy._unpack(f.read_bytes(), PW)[1]
    assert "hub/documente/a.pdf" in items and not any("_primire" in n or "-journal" in n for n in items)
    _baza(lume, 2).close()
    (lume["hub"] / "documente.db-journal").write_text("vechi", encoding="utf-8")
    safecopy.restore(f.name, PW, False, True)
    assert not (lume["hub"] / "documente.db-journal").exists()
    import sqlite3
    con = sqlite3.connect(lume["hub"] / "documente.db")
    assert con.execute("SELECT x FROM t").fetchall() == [(1,)]
    con.close()
    assert not list(lume["data"].glob("copie_*"))


def test_documente_prea_mari(lume, monkeypatch):
    _baza(lume, 1).close()
    monkeypatch.setattr(safecopy, "MAX_DOCS", 10)
    r = safecopy.run()
    assert r["status"] == "ok" and "fără documentele" in r["note"]
    items = safecopy._unpack((lume["dest"] / r["file"]).read_bytes(), PW)[1]
    assert "hub/documente.db" not in items and "hub/chats/ana/1.json" in items
