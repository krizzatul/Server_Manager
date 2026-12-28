"""Datele ARK Manager puse la loc din copia făcută de el (.arkbak), pe un manager care nu are încă date."""
import base64
import json
import subprocess
import sys

import pytest

from app import ark, arkcopy, arksetup, reinstall, safecopy, secretbox
from tools.arkbak_proba import PW, arkbak

FILES = {"config.json": json.dumps({"servers": [{"id": "a1"}, {"id": "b2"}], "users": [{"name": "igm", "totp": "SECRETTOTP"}]}).encode(), "tls/ca.key": b"CHEIE",
         "state.json": json.dumps({"a1": {"pid": 4321, "startedAt": 5, "manualStop": True}}).encode()}


@pytest.fixture
def m(tmp_path, monkeypatch):
    d = tmp_path / "Manager"
    (d / "src").mkdir(parents=True)
    for f in ("src/index.js", "package.json", "service.bat"):
        (d / f).write_text("x")
    monkeypatch.setattr(ark, "find_dir", lambda: str(d))
    monkeypatch.setattr(reinstall, "OLD_FILE", tmp_path / "vechi.json")
    c = tmp_path / "Backup ARK Server"
    c.mkdir()
    (c / "ark-manager_1.arkbak").write_bytes(arkbak(FILES))
    (c / "altceva.txt").write_text("x")
    return d, c


def test_restaurare(m):
    d, c = m
    assert arkcopy.needed() and [f["name"] for f in arkcopy.files(str(c))] == ["ark-manager_1.arkbak"]
    assert arkcopy.restore(str(c), "ark-manager_1.arkbak", PW) == {"servers": 2, "files": 3}
    assert (d / "data" / "config.json").read_bytes() == FILES["config.json"] and (d / "data" / "tls" / "ca.key").read_bytes() == b"CHEIE"
    assert json.loads((d / "data" / "state.json").read_text())["a1"] == {"pid": None, "startedAt": None, "manualStop": True}
    assert not arkcopy.needed()
    with pytest.raises(arksetup.SetupError, match="are deja date"):
        arkcopy.restore(str(c), "ark-manager_1.arkbak", PW)


def test_configuratie_deteriorata(m):
    d, c = m
    (d / "data").mkdir()
    (d / "data" / "config.json").write_text("{stricat")
    arkcopy.restore(str(c), "ark-manager_1.arkbak", PW)
    assert (d / "data" / "inainte_de_restaurare" / "config.json").read_text() == "{stricat"


@pytest.mark.parametrize("raw, text", [
    (b"altceva" * 20, "nu e o copie"), (arkbak(FILES, "alta parola"), "Parolă greșită"), (arkbak(FILES, fmt=2), "alt format"),
    (arkbak(FILES, strica=True), "deteriorată"), (arkbak({"tls/a": b"1"}), "nu e cel așteptat"), (arkbak({**FILES, "../../src/index.js": b"rau"}), "nu e cel așteptat")])
def test_refuzuri(m, raw, text):
    d, c = m
    (c / "ark-manager_1.arkbak").write_bytes(raw)
    with pytest.raises(arksetup.SetupError, match=text):
        arkcopy.restore(str(c), "ark-manager_1.arkbak", PW)
    assert not (d / "data").exists()


def test_criptat_de_alt_windows(m, monkeypatch):
    """E: rămâne la reinstalare, dar config.json e criptat cu cheia Windows-ului vechi: se restaurează, nu se pornește."""
    d, c = m
    vechi = json.dumps({"servers": [{"id": "a1", "adminPassword": "enc:v1:0a1b2c3d:AAAA"}], "secretKeys": {"0a1b2c3d": "dpapi:QUJD"}, "backup": {"dest": str(c)}})
    (d / "data").mkdir()
    (d / "data" / "config.json").write_text(vechi)
    monkeypatch.setattr(arksetup, "IS_WINDOWS", True)
    monkeypatch.setattr(secretbox, "opens_here", lambda v: True)
    assert not arkcopy.needed()                                 # același Windows: totul merge ca înainte
    monkeypatch.setattr(arksetup.time, "sleep", lambda s: None)
    raspuns = iter([False, False, True])                        # o eroare trecătoare nu înseamnă alt Windows
    monkeypatch.setattr(secretbox, "opens_here", lambda v: next(raspuns))
    assert not arkcopy.needed()
    monkeypatch.setattr(secretbox, "opens_here", lambda v: False)
    monkeypatch.setattr(secretbox, "works", lambda: False)      # nici DPAPI nu merge: nu știm nimic despre chei
    assert not arkcopy.needed()
    monkeypatch.setattr(secretbox, "works", lambda: True)
    assert not arksetup.locked({"secretKeys": {}}) and not arksetup.locked({})
    monkeypatch.setattr(secretbox, "opens_here", lambda v: v == "dpapi:BUN")
    assert not arksetup.locked({"secretKeys": {"1": "dpapi:STRAIN", "2": "dpapi:BUN"}})
    assert arkcopy.needed() and arkcopy.default_dir() == str(c)
    with pytest.raises(arksetup.SetupError, match="altui Windows"):
        arksetup.start("igm", False)
    monkeypatch.setattr(safecopy, "ark_running", lambda: True)
    with pytest.raises(arksetup.SetupError, match="rulează"):
        arkcopy.restore(str(c), "ark-manager_1.arkbak", PW)
    monkeypatch.setattr(safecopy, "ark_running", lambda: False)
    noua = json.dumps({"servers": [], "fromCopy": True}).encode()
    (c / "ark-manager_1.arkbak").write_bytes(arkbak({"config.json": noua}))
    monkeypatch.setattr(safecopy, "IS_WINDOWS", False)
    arkcopy.restore(str(c), "ark-manager_1.arkbak", PW)
    assert (d / "data" / "config.json").read_bytes() == noua and not arkcopy.needed()        # cu tot cu „fromCopy”
    assert (d / "data" / "inainte_de_restaurare" / "config.json").read_text() == vechi


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI")
def test_cheia_facuta_de_ark_manager():
    """Ca src/secrets.js: ProtectedData, fără entropie, la nivel de calculator."""
    b64 = subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Security; [Convert]::ToBase64String("
                          "[Security.Cryptography.ProtectedData]::Protect([byte[]](1..32), $null, [Security.Cryptography.DataProtectionScope]::LocalMachine))"],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert secretbox.opens_here("dpapi:" + b64) and secretbox.works()
    raw = bytearray(base64.b64decode(b64))
    raw[-20] ^= 1
    assert not secretbox.opens_here("dpapi:" + base64.b64encode(bytes(raw)).decode()) and not secretbox.opens_here("dpapi:QUJD")
    assert not secretbox.opens_here(secretbox.protect("cu entropia panoului"))


def test_nume_din_afara_dosarului(m):
    d, c = m
    for n in ("../Backup ARK Server/ark-manager_1.arkbak", "altceva.txt", ""):
        with pytest.raises(arksetup.SetupError, match="nu mai există"):
            arkcopy.restore(str(c), n, PW)
    with pytest.raises(arksetup.SetupError, match="Alege dosarul"):
        arkcopy.files("relativ")


def test_rute(m, login):
    login.confirm()
    d, c = m
    r = login.get("/api/ark/setup").json()
    assert r["nodata"] and "config.json" in r["error"]
    reinstall.OLD_FILE.write_text(json.dumps({"ark_backup": str(c)}))
    x = login.get("/api/ark/copies").json()                    # dosarul copiilor, știut din inventarul Windows-ului vechi
    assert x["dir"] == str(c) and len(x["files"]) == 1
    r = login.post("/api/ark/restore", json={"dir": str(c), "name": x["files"][0]["name"], "password": "gresita"})
    assert r.status_code == 400 and "Parolă greșită" in r.text and "gresita" not in r.text
    assert login.post("/api/ark/restore", json={"dir": str(c), "name": x["files"][0]["name"], "password": PW}).json()["servers"] == 2
