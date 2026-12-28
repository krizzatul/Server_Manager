"""Copia criptată a setărilor panoului: conținut, criptare, restaurare, refuzuri; datele aplicațiilor din copiile vechi."""
import json
import sys
import time
from pathlib import Path

import pytest

from app import ark, hub, reinstall, safecopy, secretbox, website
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
    www = tmp_path / "www"
    www.mkdir()
    (www / "index.html").write_text("<h1>eSurvey</h1>", encoding="utf-8")
    monkeypatch.setattr(website, "VERSIONS_DIR", tmp_path / "versiuni")
    monkeypatch.setattr(ark, "find_dir", lambda: None)
    monkeypatch.setattr(reinstall, "OLD_FILE", data / "windows_vechi.json")
    monkeypatch.setattr(reinstall, "inventory", lambda: {})         # pe Windows ar citi calculatorul de test
    CONFIG.pop("reinstall", None)
    CONFIG.update(site={"root": str(www)}, file_roots=[str(tmp_path)], port=8443, idrac={"password": "secret-idrac"}, alerts={"discord": {"webhook": "https://w"}})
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
    yield {"www": www, "data": data, "hub": hd, "dest": dest, "machine": machine, "tasks": tasks}
    CONFIG.clear()
    CONFIG.update(old)


def _one(lume) -> Path:
    r = safecopy.run()
    assert r["status"] == "ok", r["error"]
    return lume["dest"] / r["file"]


def _plain(d: Path, entropy) -> dict:
    """Fișierele din data, cu secretele decriptate, cum le punea panoul în copii până la 1.48."""
    out = {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file() and p.suffix != ".log"}
    conf, users = json.loads(out["config.json"]), json.loads(out["users.json"])
    if "update" in conf:
        conf["update"]["token"] = secretbox.reveal(conf["update"]["token"], entropy)
    for u in users.values():
        if u.get("totp"):
            u["totp"] = secretbox.reveal(u["totp"], entropy)
    return {**out, "config.json": json.dumps(conf).encode(), "users.json": json.dumps(users).encode()}


def _veche(lume) -> Path:
    """O copie făcută de o versiune veche a panoului: cu datele AI Hub și, dacă există, ale eSurvey Dosare."""
    man, items = safecopy.collect()
    man.update(panel_version="1.48.1", hub_version="0.10.1", hub_accounts=["ana", "dan"], hub_chats=1, hub_docs=0, note="", dosare_version="", dosare_accounts=[])
    items.update({f"hub/{n}": b for n, b in _plain(lume["hub"], safecopy.HUB_ENTROPY).items()})
    if "dosare" in lume:
        man.update(dosare_version="1.2.0", dosare_accounts=["igm"])
        items.update({f"dosare/{n}": b for n, b in _plain(lume["dosare"], safecopy.DOSARE_ENTROPY).items()
                      if not n.startswith("copii/") and n != "public.json"})
    f = lume["dest"] / "setari_2026-12-01_033000.smsafe"
    f.write_bytes(safecopy.seal(safecopy._pack(man, items), PW))
    return f


def test_criptata_si_completa(lume):
    f = _one(lume)
    raw = f.read_bytes()
    for s in (b"secret-idrac", b"TOTPPANOU", b"igm", b"manifest"):
        assert s not in raw
    man, items = safecopy._unpack(raw, PW)
    assert man["accounts"] == ["igm"]
    assert {"panou/config.json", "panou/users.json", "panou/backup_jobs.json"} <= set(items)
    assert all(n.startswith(("panou/", "site/")) for n in items) and not any(n.endswith("crash.log") for n in items)
    assert man["site"] and items["site/index.html"] == b"<h1>eSurvey</h1>"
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


def test_optiunile_vechi_sunt_ignorate(lume):
    CONFIG["safecopy"].update(hub=True, dosare=True)
    assert not {"hub", "dosare"} & set(safecopy.cfg())
    assert not any(n.startswith(("hub/", "dosare/")) for n in safecopy._unpack(_one(lume).read_bytes(), PW)[1])
    safecopy.save_cfg({"hub": True, "dosare": True})
    assert not {"hub", "dosare"} & set(CONFIG["safecopy"])


def test_restaurare_pe_alt_windows(lume):
    f = _veche(lume)
    # Windows reinstalat: altă cheie DPAPI, alt cont, alt port, Hub gol cu o conversație nouă
    lume["machine"]["id"] = "blade-nou"
    dest = CONFIG["safecopy"]["dest"]
    CONFIG.clear()
    CONFIG.update(file_roots=[str(lume["dest"])], port=9443, tls=True, safecopy={"dest": dest}, nou=1)
    (lume["data"] / "users.json").write_text('{"temp": {}}', encoding="utf-8")
    (lume["hub"] / "config.json").write_text('{"port": 8700, "backup": {"enabled": true, "time": "02:30"}}', encoding="utf-8")
    (lume["hub"] / "chats" / "ana" / "1.json").unlink()
    (lume["hub"] / "chats" / "ana" / "2.json").write_text("nouă", encoding="utf-8")
    assert safecopy.restore(f.name, PW, True, True) == {"panel": True, "hub": True, "dosare": False, "ark": False}
    assert CONFIG["port"] == 9443 and CONFIG["idrac"]["password"] == "secret-idrac" and "nou" not in CONFIG
    disk = json.loads((lume["data"] / "config.json").read_text(encoding="utf-8"))
    assert disk["idrac"]["password"].startswith("dpapi:") and disk["safecopy"]["passphrase"].startswith("dpapi:")
    assert secretbox.reveal(disk["idrac"]["password"]) == "secret-idrac"
    users = json.loads((lume["data"] / "users.json").read_text(encoding="utf-8"))
    assert list(users) == ["igm"] and secretbox.reveal(users["igm"]["totp"]) == "TOTPPANOU"
    hc = json.loads((lume["hub"] / "config.json").read_text(encoding="utf-8"))
    assert hc["port"] == 8700 and hc["name"] == "hub.x"
    assert hc["backup"] == {"enabled": True, "time": "02:30"}          # copia pe care și-o face Hub-ul rămâne pornită
    assert secretbox.reveal(hc["update"]["token"], safecopy.HUB_ENTROPY) == "TOKENHUB"
    hu = json.loads((lume["hub"] / "users.json").read_text(encoding="utf-8"))
    assert secretbox.reveal(hu["ana"]["totp"], safecopy.HUB_ENTROPY) == "TOTPHUB"
    assert (lume["hub"] / "chats" / "ana" / "1.json").exists() and (lume["hub"] / "chats" / "ana" / "2.json").exists()
    assert (lume["data"] / "inainte_de_restaurare" / "users.json").read_text(encoding="utf-8") == '{"temp": {}}'
    assert not hub._watch["paused"] and not safecopy._state["running"]
    assert lume["tasks"] == ["Stop", "Start"]
    # copia de dinainte nu intră în următoarea copie
    assert not any("inainte_de" in n for n in safecopy.collect()[1])


def test_secret_nedecriptabil_opreste_copia(lume):
    lume["machine"]["id"] = "alt-windows"
    r = safecopy.run()
    assert r["status"] == "error" and "decripta" in r["error"]
    assert not list(lume["dest"].iterdir())


def test_hub_care_nu_se_opreste(lume, monkeypatch):
    f = _veche(lume)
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
    assert sorted(p.name for p in lume["dest"].iterdir() if p.is_file()) == ["altceva.smsafe", "setari_2026-01-03_000000.smsafe", f.name]


def test_parola_nu_ajunge_in_browser(lume, login):
    login.confirm()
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
    _baza(lume, 1).close()
    (lume["hub"] / "documente").mkdir()
    (lume["hub"] / "documente" / "a.pdf").write_text("pdf", encoding="utf-8")
    f = _veche(lume)
    (lume["hub"] / "documente" / "a.pdf").unlink()
    _baza(lume, 2).close()
    (lume["hub"] / "documente.db-journal").write_text("vechi", encoding="utf-8")
    safecopy.restore(f.name, PW, False, True)
    assert not (lume["hub"] / "documente.db-journal").exists() and (lume["hub"] / "documente" / "a.pdf").exists()
    import sqlite3
    con = sqlite3.connect(lume["hub"] / "documente.db")
    assert con.execute("SELECT x FROM t").fetchall() == [(1,)]
    con.close()


def test_nu_restaureaza_peste_o_copie_in_curs(lume):
    f = _veche(lume)
    (lume["hub"] / "backup_history.json").write_text(json.dumps([{"kind": "copie", "status": "running", "ts": time.time()}]), encoding="utf-8")
    with pytest.raises(safecopy.SafeError, match="copia de siguranță"):
        safecopy.restore(f.name, PW, False, True)
    assert lume["tasks"] == [] and not safecopy._state["running"]


def test_copia_noua_nu_are_datele_aplicatiilor(lume):
    f = _one(lume)
    i = safecopy.inspect(f.name, PW)
    assert not i["has_hub"] and not i["has_dosare"]
    with pytest.raises(safecopy.SafeError, match="nu conține datele eSurvey AI Hub"):
        safecopy.restore(f.name, PW, False, True)
    with pytest.raises(safecopy.SafeError, match="nu conține datele eSurvey Dosare"):
        safecopy.restore(f.name, PW, False, False, True)
