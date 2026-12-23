"""Datele ARK Manager puse la loc din copia făcută de el (.arkbak), pe un manager care nu are încă date."""
import json

import pytest

from app import ark, arkcopy, arksetup, reinstall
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


def test_nume_din_afara_dosarului(m):
    d, c = m
    for n in ("../Backup ARK Server/ark-manager_1.arkbak", "altceva.txt", ""):
        with pytest.raises(arksetup.SetupError, match="nu mai există"):
            arkcopy.restore(str(c), n, PW)
    with pytest.raises(arksetup.SetupError, match="Alege dosarul"):
        arkcopy.files("relativ")


def test_rute(m, login):
    d, c = m
    r = login.get("/api/ark/setup").json()
    assert r["nodata"] and "config.json" in r["error"]
    reinstall.OLD_FILE.write_text(json.dumps({"ark_backup": str(c)}))
    x = login.get("/api/ark/copies").json()                    # dosarul copiilor, știut din inventarul Windows-ului vechi
    assert x["dir"] == str(c) and len(x["files"]) == 1
    r = login.post("/api/ark/restore", json={"dir": str(c), "name": x["files"][0]["name"], "password": "gresita"})
    assert r.status_code == 400 and "Parolă greșită" in r.text and "gresita" not in r.text
    assert login.post("/api/ark/restore", json={"dir": str(c), "name": x["files"][0]["name"], "password": PW}).json()["servers"] == 2
