"""Reinstalarea Windows-ului: kitul, ARK și site-ul în copie, pașii rămași după, verificarea de dinainte, instalarea din copie."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import test_copie_setari
from app import ai, ark, arksetup, auth, dosare, hub, reinstall, safecopy, secretbox, updater, website
from app.config import CONFIG, save_config
from test_copie_setari import PW

lume = test_copie_setari.lume
VECHI = {"machine": "vechi", "computer": "BLADE", "timezone": "GTB Standard Time", "apps": ["dosare"], "mariadb": True, "models": ["bge-m3:latest"],
         "net": [{"name": "Ethernet", "ip": ["192.168.50.101/24"], "gateway": "192.168.50.1", "dns": ["1.1.1.1"], "dhcp": False}],
         "shares": [{"name": "Lucrari", "path": "D:\\Lucrari"}], "users": [{"name": "igm", "admin": True}], "rules": [{"name": "Plotter", "action": "Allow", "port": "TCP 9100"}],
         "tasks": [], "programs": [{"name": "Python 3.12.4 (64-bit)", "version": "3.12.4"}, {"name": "ODA File Converter 25.4.0", "version": "25.4"}], "volumes": [{"letter": "D", "label": "Date"}]}


@pytest.fixture
def blade(lume, monkeypatch, tmp_path):
    """Panoul cu acces din internet și cu ARK Manager alături."""
    a = tmp_path / "ESRV ARK" / "Manager"
    for n, t in {"src/index.js": "// cod", "public/index.html": "<html>", "package.json": "{}", "service.bat": "rem", "node_modules/x/i.js": "mare", "data/logs/manager.log": "jurnal", "data/restore-previous/x/config.json": "{}",
                 "data/tls/ca.key": "CHEIE", "data/config.json": json.dumps({"panel": {"port": 1}, "servers": [{"id": "a1", "name": "Island"}], "webhook": "https://secret"})}.items():
        (a / n).parent.mkdir(parents=True, exist_ok=True)
        (a / n).write_text(t, encoding="utf-8")
    monkeypatch.setattr(ark, "find_dir", lambda: CONFIG.get("ark", {}).get("dir") if ark._valid(CONFIG.get("ark", {}).get("dir")) else None)
    monkeypatch.setattr(arksetup, "listening", lambda port: False)
    monkeypatch.setattr(dosare.APP, "find_dir", lambda: None)
    monkeypatch.setattr(reinstall, "inventory", lambda: dict(VECHI))
    monkeypatch.setattr(reinstall, "machine_id", lambda: "vechi")
    monkeypatch.setattr(ai, "api", lambda *x, **k: {"models": []})
    CONFIG["ark"] = {"dir": str(a)}
    CONFIG["public"] = {"active": True, "domain": "panou.esurvey.ro", "port": 8443, "extra": ["www.esurvey.ro"], "hub": {"domain": "ai.esurvey.ro"}, "dosare": {"domain": "ocpi.esurvey.ro"}}
    save_config(CONFIG)
    lume["ark"] = a
    yield lume


def test_kitul(blade):
    r = safecopy.run()
    assert r["status"] == "ok" and r["ark"] and r["site"] and r["note"] == "", r
    kit = blade["dest"] / "Reinstalare"
    assert sorted(p.name for p in kit.iterdir()) == ["CITESTE-MA.txt", "REINSTALARE.cmd", "REINSTALARE.ps1", "ServerManager.zip", "versiune.txt"]
    names = zipfile.ZipFile(kit / "ServerManager.zip").namelist()
    assert {"app/main.py", "instalare.ps1", "requirements.lock", "tools/kit/REINSTALARE.ps1", "static/index.html"} <= set(names)
    assert not any(n.startswith(("data", "site", ".venv")) for n in names)
    t = (kit / "CITESTE-MA.txt").read_text(encoding="utf-8-sig")
    assert "192.168.50.101/24" in t and "panou.esurvey.ro" in t and "ai.esurvey.ro" in t and PW not in t
    assert (kit / "versiune.txt").read_text() == updater.current_version()


def test_copia_e_buna_si_fara_kit(blade, monkeypatch):
    monkeypatch.setattr(reinstall, "write_kit", lambda *a: (_ for _ in ()).throw(OSError("disc plin")))
    monkeypatch.setattr(reinstall, "inventory", lambda: (_ for _ in ()).throw(RuntimeError("PowerShell")))
    r = safecopy.run()
    assert r["status"] == "ok" and "disc plin" in r["note"] and "inventarul" in r["note"]


def _cu_date(blade, f) -> str:
    """O copie făcută de panou până la 1.52, cu tot cu datele ARK."""
    man, items = safecopy._unpack((blade["dest"] / f).read_bytes(), PW)
    items["ark/data/config.json"] = (blade["ark"] / "data" / "config.json").read_bytes()
    out = blade["dest"] / "setari_2026-12-01_033000.smsafe"
    out.write_bytes(safecopy.seal(safecopy._pack(man, items), PW))
    return out.name


def test_ark_in_copie_si_inapoi(blade):
    f = safecopy.run()["file"]
    items = safecopy._unpack((blade["dest"] / f).read_bytes(), PW)[1]
    assert {n for n in items if n.startswith("ark/")} == {"ark/src/index.js", "ark/public/index.html", "ark/package.json", "ark/service.bat"}
    a = blade["ark"]
    veche = _cu_date(blade, f)
    import shutil
    shutil.rmtree(a)                                       # discul Windows-ului a fost șters
    CONFIG.pop("ark")
    i = safecopy.inspect(f, PW)
    assert i["has_ark"] and not i["has_ark_data"] and safecopy.inspect(veche, PW)["has_ark_data"]
    assert safecopy.restore(f, PW, False, False, False, True)["ark"]
    assert (a / "src" / "index.js").read_text() == "// cod" and not (a / "data").exists()
    # o copie veche a panoului (până la 1.52) are și datele
    safecopy.restore(veche, PW, False, False, False, True)
    assert "https://secret" in (a / "data" / "config.json").read_text(encoding="utf-8")
    assert CONFIG["ark"]["dir"] == str(a)
    # managerul e la loc și mai nou: programul nu se suprascrie, datele da, iar cele de acum rămân alături
    (a / "src" / "index.js").write_text("// mai nou")
    (a / "data" / "config.json").write_text("{}")
    safecopy.restore(veche, PW, False, False, False, True)
    assert (a / "src" / "index.js").read_text() == "// mai nou" and (a / "data" / "inainte_de_restaurare" / "config.json").read_text() == "{}"


def test_ark_pornit(blade, monkeypatch):
    f = safecopy.run()["file"]
    monkeypatch.setattr(arksetup, "listening", lambda port: True)
    with pytest.raises(safecopy.SafeError, match="rulează"):
        safecopy.restore(f, PW, True, False, False, True)


def _alt_windows(blade, monkeypatch):
    f = safecopy.run()["file"]
    blade["machine"]["id"] = "blade-nou"
    monkeypatch.setattr(reinstall, "machine_id", lambda: "nou")
    CONFIG.clear()
    CONFIG.update(port=8443, host="0.0.0.0", tls=True, file_roots=["C:\\"])
    (blade["www"] / "index.html").write_text("gol", encoding="utf-8")
    man = safecopy.restore_file(blade["dest"] / f, PW)
    return man


def test_din_copie_pe_alt_windows(blade, monkeypatch):
    man = _alt_windows(blade, monkeypatch)
    assert man["accounts"] == ["igm"] and CONFIG["idrac"]["password"] == "secret-idrac"
    assert not CONFIG.get("public") and CONFIG["port"] == 8443 and CONFIG["host"] == "0.0.0.0"       # la fel de accesibil ca o instalare nouă
    assert CONFIG["reinstall"]["public"] == {"domain": "panou.esurvey.ro", "extra": ["www.esurvey.ro"], "hub": "ai.esurvey.ro", "dosare": "ocpi.esurvey.ro"}
    assert (blade["www"] / "index.html").read_text(encoding="utf-8") == "<h1>eSurvey</h1>"
    users = json.loads((blade["data"] / "users.json").read_text(encoding="utf-8"))
    assert secretbox.reveal(users["igm"]["totp"]) == "TOTPPANOU"


def test_pasii_de_dupa(blade, monkeypatch):
    _alt_windows(blade, monkeypatch)
    now = {**VECHI, "machine": "nou", "net": [{"ip": ["192.168.50.77/24"]}], "shares": [], "rules": [], "mariadb": False, "programs": [{"name": "Python 3.12.10 (64-bit)"}]}
    monkeypatch.setattr(reinstall, "inventory", lambda: now)
    a = reinstall.after(force=True)
    r = {x["key"]: x for x in a["rows"]}
    assert r["ip"]["level"] == "bad" and "192.168.50.101" in r["ip"]["text"]
    assert r["public"]["act"] == {"label": "Pornește", "public": "panou", "domain": "panou.esurvey.ro"}
    assert r["extra"]["act"] is None and r["dosare"]["level"] == "bad" and r["dosare_public"]["act"] is None      # întâi panoul, apoi celelalte
    assert "bge-m3" in r["modele"]["text"] and r["db"]["level"] == "bad" and r["ark"]["level"] == "bad"
    assert {g["title"]: [i["name"] for i in g["items"]] for g in a["missing"]} == {"Partajări": ["Lucrari"], "Reguli de firewall": ["Plotter"], "Programe": ["ODA File Converter 25.4.0"]}
    CONFIG["public"] = {"active": True, "domain": "panou.esurvey.ro", "port": 8443}
    r = {x["key"]: x for x in reinstall.after()["rows"]}
    assert r["public"]["level"] == "ok" and r["extra"]["act"]["domain"] == "www.esurvey.ro"
    reinstall.done()
    assert reinstall.after() is None and not reinstall.OLD_FILE.exists()


def test_acelasi_windows_nu_porneste_lista(blade):
    f = safecopy.run()["file"]
    CONFIG["reinstall"] = {"time": "x"}
    safecopy.restore(f, PW, True, False)
    assert "reinstall" not in CONFIG and CONFIG["public"]["active"]


def test_verificarea_de_dinainte(blade, monkeypatch, login):
    monkeypatch.setattr(hub, "check_update", lambda: {"error": None})
    monkeypatch.setattr(reinstall, "_place", lambda p: ("ok", p) if p else ("bad", "nu e ales niciun dosar"))
    r = {x["key"]: x["level"] for x in reinstall.readiness()["rows"]}
    assert r["panou"] == r["kit"] == r["ark"] == "bad" and r["hub"] == "bad"
    safecopy.run()
    d = login.get("/api/reinstall").json()
    assert "Actualizează managerul" in next(x["text"] for x in d["rows"] if x["key"] == "arkcopie")       # fără copie proprie, datele s-ar pierde
    r = {x["key"]: x["level"] for x in d["rows"]}
    assert r["arkcopie"] == "bad" and r["panou"] == r["kit"] == r["ark"] == r["site"] == "ok" and d["after"] is None and d["level"] == "bad"
    assert PW not in json.dumps(d) and "secret" not in json.dumps(d)


def test_locul_copiilor(monkeypatch):
    monkeypatch.setattr(reinstall, "SYSTEM_DRIVE", "C")
    monkeypatch.setattr(reinstall, "_disk_of", lambda p: "rețea" if p.startswith("\\\\") else {"C": 0, "D": 0, "E": 1}[p[0]])
    assert [reinstall._place(p)[0] for p in ("", "C:\\x", "D:\\x", "E:\\x", "\\\\nas\\x")] == ["bad", "bad", "warn", "ok", "ok"]


def test_secretul_necitibil_nu_se_pierde(lume):
    """DPAPI care nu răspunde o clipă (sau alt Windows) nu are voie să șteargă secretele la următoarea salvare."""
    from app import config
    raw = json.loads((lume["data"] / "config.json").read_text(encoding="utf-8"))["idrac"]["password"]
    lume["machine"]["id"] = "alt"
    c = secretbox.config_from_disk(json.loads((lume["data"] / "config.json").read_text(encoding="utf-8")))
    assert c["idrac"]["password"] == ""
    config.save_config(c)
    assert json.loads((lume["data"] / "config.json").read_text(encoding="utf-8"))["idrac"]["password"] == raw
    c["idrac"]["password"] = "nouă"
    assert secretbox.config_for_disk(c)["idrac"]["password"].startswith("dpapi:") and secretbox.config_for_disk(c)["idrac"]["password"] != raw
    secretbox._unread.clear()


def test_cont_fara_2fa_nu_intra(monkeypatch):
    monkeypatch.setattr(auth, "get_users", lambda: {"igm": {"password": auth.hash_password("o-parola-lunga"), "totp": ""}})
    assert auth.check_login("igm", "o-parola-lunga", "000000") is False


def _conf(tmp_path, *args, **env):
    """configurare.py într-o copie goală a panoului, ca în instalare.ps1."""
    import os
    import shutil
    root = Path(__file__).resolve().parents[1]
    d = tmp_path / "ServerManager"
    if not d.exists():
        d.mkdir()
        shutil.copytree(root / "app", d / "app", ignore=shutil.ignore_patterns("__pycache__"))
        for f in ("configurare.py", "VERSION"):
            shutil.copy(root / f, d / f)
    r = subprocess.run([sys.executable, "configurare.py", *args], cwd=d, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
                       env={**os.environ, "PYTHONUTF8": "1", **env})
    return d, r


def test_configurare_din_copie(blade, tmp_path):
    f = blade["dest"] / safecopy.run()["file"]
    d, r = _conf(tmp_path, "--din-copie", str(f), SM_PAROLA_COPIEI="alta parola gresita")
    assert r.returncode == 1 and "Parolă greșită" in r.stdout and not (d / "data" / "users.json").exists()
    CONFIG["site"] = {}
    save_config(CONFIG)
    f = blade["dest"] / safecopy.run()["file"]
    d, r = _conf(tmp_path, "--din-copie", str(f), SM_PAROLA_COPIEI=PW)
    assert r.returncode == 0 and "igm" in r.stdout, r.stdout + r.stderr
    assert (d / "data" / "cert.pem").exists() and (d / "site" / "www" / "index.html").exists()
    c = json.loads((d / "data" / "config.json").read_text(encoding="utf-8"))
    assert c["port"] == 8443 and c["reinstall"]["public"]["domain"] == "panou.esurvey.ro"
    assert _conf(tmp_path, "--la-instalare")[1].returncode == 0             # a doua rulare nu mai cere cont
    assert _conf(tmp_path, "--port", "9443")[1].stdout.split()[-1] == "9443"
    c.update(public={"active": True, "domain": "x.ro", "port": 8443}, port=8444)
    (d / "data" / "config.json").write_text(json.dumps(c), encoding="utf-8")
    assert _conf(tmp_path, "--port", "0")[1].stdout.split()[-1] == _conf(tmp_path, "--port", "8443")[1].stdout.split()[-1] == "8444"
    assert _conf(tmp_path, "--adresa")[1].stdout.strip() == "https://x.ro:8443"


def test_site_absent_nu_se_atinge(blade):
    (blade["www"] / "index.html").unlink()
    f = safecopy.run()["file"]
    (blade["www"] / "index.html").write_text("de acum", encoding="utf-8")
    safecopy.restore(f, PW, True, False)
    assert (blade["www"] / "index.html").read_text(encoding="utf-8") == "de acum" and not website.versions()


